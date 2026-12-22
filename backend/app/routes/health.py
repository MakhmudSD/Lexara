import logging
import os
import re

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.dependencies import get_db
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


def _release_revision() -> str | None:
    commit = os.getenv("RENDER_GIT_COMMIT", "").strip().lower()
    return commit if re.fullmatch(r"[0-9a-f]{40}", commit) and commit.strip("0") else None


@router.get("/health", response_model=HealthResponse)
def health_check(response: Response, db: Session = Depends(get_db)) -> HealthResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        logger.exception("Health check DB ping failed")
        db_status = "error"
    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded", db=db_status, revision=_release_revision(),
    )
