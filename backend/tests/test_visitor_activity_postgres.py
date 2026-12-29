"""Optional real PostgreSQL check; never points at external or production DBs."""
from datetime import datetime, timedelta, timezone
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import os

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.routes import visitor_activity as activity


def test_real_postgres_visitor_caps_and_retention(monkeypatch):
    socket = os.getenv("LEXARA_VISITOR_TEST_PG_SOCKET")
    if not socket:
        pytest.skip("set LEXARA_VISITOR_TEST_PG_SOCKET to a fresh isolated local test socket")
    path = Path(socket).resolve()
    assert path.parent.parent == Path("/private/tmp") and path.parent.name.startswith("lexara-visitor-")
    assert path.name == "pgsocket"
    engine = create_engine("postgresql://lexara_test@/visitor_activity_test",
                           connect_args={"host": str(path), "port": 55487}, pool_pre_ping=True)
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
    event=synthetic()
    record(event)
    record(event)  # replay idempotence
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
    engine.dispose()
