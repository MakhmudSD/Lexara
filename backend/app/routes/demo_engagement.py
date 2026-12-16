"""Counts of tagged interactions, never visitor profiles."""
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.auth import require_admin
from app.core.dependencies import get_db
from app.core.limiter import limiter

router = APIRouter(tags=["demo engagement"])


class CampaignInput(BaseModel):
    label: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")


def record(db: Session, raw_id: str | None, *, sign_in: bool = False) -> None:
    try:
        if not raw_id or len(raw_id) != 36 or UUID(raw_id).version != 4:
            return
    except ValueError:
        return
    try:
        db.execute(text("""UPDATE demo_campaigns
             SET opens = least(1000000, opens + :opens),
                 signins = least(1000000, signins + :signins)
             WHERE id = CAST(:id AS uuid) AND created_at > now() - interval '30 days'"""),
            {"id": raw_id, "opens": int(not sign_in), "signins": int(sign_in)})
        db.commit()
    except SQLAlchemyError:
        db.rollback()  # Analytics failure must not block authentication.


@router.post("/demo-engagement/{campaign_id}/open", status_code=204)
@limiter.limit("20/minute")
def open_link(request: Request, campaign_id: UUID, db: Session = Depends(get_db)) -> Response:
    record(db, str(campaign_id))
    return Response(status_code=204)


@router.get("/admin/demo-engagement", dependencies=[Depends(require_admin)])
def list_campaigns(db: Session = Depends(get_db)) -> list[dict]:
    return [dict(row) for row in db.execute(text("""SELECT id, label, opens, signins FROM demo_campaigns
        WHERE created_at > now() - interval '30 days' ORDER BY created_at DESC LIMIT 100""")).mappings()]


@router.post("/admin/demo-engagement", dependencies=[Depends(require_admin)], status_code=201)
def create_campaign(payload: CampaignInput, db: Session = Depends(get_db)) -> dict:
    db.execute(text("LOCK TABLE demo_campaigns IN SHARE ROW EXCLUSIVE MODE"))
    db.execute(text("DELETE FROM demo_campaigns WHERE created_at <= now() - interval '30 days'"))
    row = db.execute(text("""INSERT INTO demo_campaigns (id,label)
        SELECT CAST(:id AS uuid), :label WHERE (SELECT count(*) FROM demo_campaigns) < 100
        RETURNING id,label"""), {"id": str(uuid4()), "label": payload.label}).mappings().first()
    db.commit()
    if row is None:
        raise HTTPException(status_code=409, detail="Active demo link limit reached")
    return dict(row)
