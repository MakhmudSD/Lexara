"""Real PostgreSQL gate using a newly initialized private Unix-socket cluster."""
from datetime import datetime, timedelta, timezone
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import tempfile
import time

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.routes import visitor_activity as activity


@pytest.fixture()
def isolated_postgres():
    required = os.getenv("LEXARA_VISITOR_TEST_REQUIRE_PG") == "1"
    if not required:
        pytest.skip("hosted backend CI requires this test; set LEXARA_VISITOR_TEST_REQUIRE_PG=1 locally")
    configured = os.getenv("LEXARA_VISITOR_TEST_PG_BIN")
    if configured:
        bin_dir = Path(configured)
    else:
        pg_config = shutil.which("pg_config")
        assert pg_config, "PostgreSQL server tools are required"
        bin_dir = Path(subprocess.check_output([pg_config, "--bindir"], text=True).strip())
    for name in ("initdb", "pg_ctl", "createdb"):
        assert (bin_dir / name).is_file(), f"Missing PostgreSQL server binary: {name}"
    # Never accept a DSN, TCP host, socket from another process, or inherited
    # PG* connection settings. Create and own the entire disposable cluster.
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    def run(name, *args):
        return subprocess.run([str(bin_dir / name), *map(str, args)], env=env,
                              check=True, capture_output=True, text=True, timeout=60)
    # /tmp keeps Unix socket addresses below macOS's short path limit; unlike
    # /private/tmp/lexara-visitor-* the Linux CI path works unchanged.
    with tempfile.TemporaryDirectory(prefix="lexara-visitor-", dir="/tmp") as root:
        root = Path(root)
        data, socket = root / "data", root / "socket"
        socket.mkdir(mode=0o700)
        run("initdb", "-D", data, "-U", "lexara_test", "--no-locale",
            "--encoding=UTF8", "--auth-local=trust", "--auth-host=reject")
        started = False
        engine = None
        port = 55487  # same port is safe in each distinct private socket; no TCP
        try:
            run("pg_ctl", "-D", data, "-l", root / "postgres.log", "-w", "-t", 30,
                "-o", f"-h '' -k {socket} -p {port}", "start")
            started = True
            run("createdb", "-h", socket, "-p", port, "-U", "lexara_test",
                "--maintenance-db=postgres", "visitor_activity_test")
            engine = create_engine("postgresql://lexara_test@/visitor_activity_test",
                                   connect_args={"host": str(socket), "port": port}, pool_pre_ping=True)
            yield engine
        finally:
            if engine is not None:
                engine.dispose()
            # If pg_ctl timed out after spawning, still stop our own cluster.
            if started or (data / "postmaster.pid").exists():
                run("pg_ctl", "-D", data, "-m", "fast", "-w", "-t", 30, "stop")


def test_real_postgres_visitor_caps_and_retention(monkeypatch, isolated_postgres):
    engine = isolated_postgres
    with engine.begin() as connection:
        assert connection.execute(text("select current_database()")).scalar() == "visitor_activity_test"
        assert connection.execute(text("select count(*) from pg_tables where schemaname='public'")).scalar() == 0
        spec = spec_from_file_location("visitor_migration", Path(__file__).parents[1] / "alembic/versions/021_visitor_activity.py")
        migration = module_from_spec(spec)
        spec.loader.exec_module(migration)
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        connection.execute(text("INSERT INTO visitor_activity (id,visited_at,path,source) VALUES (:id,:ts,'/','direct-or-unknown')"),
                           {"id": str(uuid4()), "ts": datetime.now(timezone.utc)-timedelta(days=8)})

    def synthetic():
        return activity.Visit(event_id=str(uuid4()),path="/",source="github.com",
                              country="US",network="8.8.8.0/24")

    def record(event):
        with Session(engine) as db:
            activity._record(db,event)

    monkeypatch.setattr(activity,"MAX_DAILY_EVENTS",4)
    monkeypatch.setattr(activity,"MAX_PER_MINUTE",2)
    now = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
    monkeypatch.setattr(activity, "_utc_minute", lambda: now)
    event = synthetic()
    # Synthetic activation proof: the signed HTTP receiver really delivers one
    # row into PostgreSQL; a different relay secret is rejected, not a receipt.
    # No real provider or live DB. The admin UI reports configuration separately.
    relay_secret = "synthetic-local-relay-only-000000000000000000"
    monkeypatch.setenv("VISITOR_ACTIVITY_COLLECT", "1")
    monkeypatch.setenv("VISITOR_ACTIVITY_RELAY_SECRET", relay_secret)
    monkeypatch.setattr(activity, "_count", 0)
    monkeypatch.setattr(activity, "_minute", -1)
    monkeypatch.setattr(activity, "_pending", 0)
    app = FastAPI()
    app.include_router(activity.router)
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[activity.get_db] = session
    content = json.dumps(event.model_dump()).encode()
    def send(client, secret):
        ts = str(int(time.time()))
        signature = hmac.new(secret.encode(), ts.encode() + b"." + content, hashlib.sha256).hexdigest()
        return client.post("/visitor-activity/ingest", content=content, headers={
            "Content-Type": "application/json", "X-Visitor-Time": ts, "X-Visitor-Signature": signature,
        })
    with TestClient(app) as client:
        assert send(client, "synthetic-mismatched-secret").status_code == 403
        with engine.begin() as connection:
            assert connection.execute(text("select count(*) from visitor_activity where id=:id"),
                                      {"id": event.event_id}).scalar() == 0
        assert send(client, relay_secret).status_code == 204
        assert send(client, relay_secret).status_code == 204  # replay idempotence
    with engine.begin() as connection:
        assert connection.execute(text("select count(*) from visitor_activity")).scalar() == 1
        assert connection.execute(text("select visited_at from visitor_activity")).scalar().second == 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(record, [synthetic() for _ in range(12)]))
    with engine.begin() as connection:
        # Multiple separate sessions bypass the process budget but cannot exceed the global minute cap.
        assert connection.execute(text("select count(*) from visitor_activity")).scalar() == 2
    now += timedelta(minutes=1)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(record, [synthetic() for _ in range(12)]))
    now += timedelta(minutes=1)
    record(synthetic())
    with engine.begin() as connection:
        assert connection.execute(text("select count(*) from visitor_activity")).scalar() == 4
        assert connection.execute(text("select count(*) from visitor_activity where visited_at < now()-interval '7 days'")).scalar() == 0
        assert connection.execute(text("select count(*) from visitor_activity where network is not null")).scalar() == 4
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert connection.execute(text("select count(*) from pg_tables where schemaname='public'")).scalar() == 0
