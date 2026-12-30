"""Receive only sanitized, signed Vercel landing-page telemetry."""
import hashlib
import hmac
import ipaddress
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.auth import require_admin
from app.core.dependencies import get_db

router = APIRouter(tags=["visitor activity"])
RETENTION_DAYS = 7
MAX_DAILY_EVENTS = 1000
MAX_PER_MINUTE = 20
MAX_PENDING = 2
MAX_BODY_BYTES = 384
_lock = threading.Lock()
_minute = -1
_count = 0
_pending = 0

Source = Literal[
    "direct-or-unknown", "other-external", "github.com", "linkedin.com",
    "mail.google.com", "google.com", "bing.com", "hh.uz", "hh.ru", "t.me", "wellfound.com",
]


class Visit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    event_id: str
    path: Literal["/"]
    source: Source
    country: str | None = None
    network: str | None = None

    @field_validator("event_id")
    @classmethod
    def is_event_id(cls, value: str) -> str:
        if len(value) != 36 or str(UUID(value)) != value or UUID(value).version != 4:
            raise ValueError("invalid event ID")
        return value

    @field_validator("country")
    @classmethod
    def country_code(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Z]{2}", value):
            raise ValueError("invalid country code")
        return None if value in {"XX", "ZZ"} else value

    @field_validator("network")
    @classmethod
    def masked_only(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if len(value) > 48 or "%" in value:
            raise ValueError("invalid network")
        network = ipaddress.ip_network(value, strict=True)
        if network.prefixlen != (24 if network.version == 4 else 48):
            raise ValueError("invalid network prefix")
        if not network.network_address.is_global:
            return None
        return str(network)


def _secret() -> str | None:
    secret = os.getenv("VISITOR_ACTIVITY_RELAY_SECRET", "")
    return secret if os.getenv("VISITOR_ACTIVITY_COLLECT") == "1" and len(secret) >= 32 else None


def _allow_write() -> bool:
    global _minute, _count, _pending
    with _lock:
        minute = int(time.monotonic() // 60)
        if minute != _minute:
            _minute, _count = minute, 0
        if _count >= MAX_PER_MINUTE or _pending >= MAX_PENDING:
            return False
        _count += 1
        _pending += 1
        return True


def _release_write() -> None:
    global _pending
    with _lock:
        _pending -= 1


def _verify(secret: str, timestamp: str, signature: str, body: bytes) -> bool:
    if not re.fullmatch(r"\d{10}", timestamp) or not re.fullmatch(r"[0-9a-f]{64}", signature):
        return False
    if abs(int(time.time()) - int(timestamp)) > 60:
        return False
    expected = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def _utc_minute() -> datetime:
    return datetime.now(timezone.utc).replace(second=0, microsecond=0)


def _record(db: Session, event: Visit) -> None:
    now = _utc_minute()
    midnight = now.replace(hour=0, minute=0)
    try:
        # Serialize the bounded insert on all workers. A blocked lock fails fast.
        db.execute(text("SET LOCAL lock_timeout = '100ms'"))
        db.execute(text("SET LOCAL statement_timeout = '1000ms'"))
        db.execute(text("LOCK TABLE visitor_activity IN SHARE ROW EXCLUSIVE MODE"))
        db.execute(text("DELETE FROM visitor_activity WHERE visited_at < :cutoff"),
                   {"cutoff": now - timedelta(days=RETENTION_DAYS)})
        db.execute(text("""INSERT INTO visitor_activity (id, visited_at, path, source, country, network)
            SELECT :id, :visited_at, :path, :source, :country, :network
            WHERE (SELECT count(*) FROM visitor_activity WHERE visited_at >= :midnight) < :daily_cap
              AND (SELECT count(*) FROM visitor_activity WHERE visited_at >= :visited_at) < :minute_cap
            ON CONFLICT (id) DO NOTHING"""),
            {"id": event.event_id, "visited_at": now, "path": event.path, "source": event.source,
             "country": event.country, "network": event.network, "midnight": midnight, "daily_cap": MAX_DAILY_EVENTS, "minute_cap": MAX_PER_MINUTE})
        db.commit()
    except SQLAlchemyError:
        db.rollback()  # no telemetry errors or raw visitor details logged


@router.post("/visitor-activity/ingest", status_code=204, include_in_schema=False)
async def ingest(request: Request, db: Session = Depends(get_db)) -> Response:
    if "authorization" in request.headers or "cookie" in request.headers or request.headers.get("sec-gpc") == "1" or request.headers.get("dnt") == "1":
        raise HTTPException(403, "Visitor relay unavailable")
    secret = _secret()
    ts = request.headers.get("x-visitor-time", "")
    signature = request.headers.get("x-visitor-signature", "")
    if not secret or not re.fullmatch(r"\d{10}", ts) or not re.fullmatch(r"[0-9a-f]{64}", signature):
        raise HTTPException(403, "Visitor relay unavailable")
    length = request.headers.get("content-length", "")
    if not length.isascii() or not length.isdigit() or len(length) > 3 or not 0 < int(length) <= MAX_BODY_BYTES:
        raise HTTPException(413, "Invalid telemetry size")
    if request.headers.get("content-type", "").lower() != "application/json":
        raise HTTPException(415, "Invalid telemetry type")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY_BYTES:
            raise HTTPException(413, "Invalid telemetry size")
        body.extend(chunk)
    if not _verify(secret, ts, signature, bytes(body)):
        raise HTTPException(403, "Visitor relay unavailable")
    try:
        event = Visit.model_validate_json(body)
    except (ValidationError, ValueError):
        # Avoid echoing arbitrary inputs in validation responses.
        raise HTTPException(400, "Invalid visitor activity") from None
    if _allow_write():
        try:
            await run_in_threadpool(_record, db, event)
        finally:
            _release_write()
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/admin/visitor-activity", dependencies=[Depends(require_admin)])
def admin_visitors(response: Response, db: Session = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
    # Prune on admin read as well as ingest. Never display expired records.
    db.execute(text("DELETE FROM visitor_activity WHERE visited_at < :cutoff"), {"cutoff": cutoff})
    total = db.execute(text("SELECT count(*) FROM visitor_activity WHERE visited_at >= :cutoff"),
                       {"cutoff": cutoff}).scalar_one()
    rows = db.execute(text("""SELECT visited_at, path, source, country, network
        FROM visitor_activity WHERE visited_at >= :cutoff ORDER BY visited_at DESC, id DESC LIMIT 100"""),
        {"cutoff": cutoff}).mappings().all()
    db.commit()
    # A local receiver setting cannot prove the edge relay is enabled, its secret
    # matches, or the latest request arrived. Only accepted rows are evidence of
    # prior delivery. No additional diagnostic writes or unauthenticated counters.
    return {"collection_configured": bool(_secret()), "retention_days": RETENTION_DAYS,
            "latest_recorded_at": rows[0]["visited_at"] if rows else None,
            "total_events": total, "rows": [dict(row) for row in rows]}
