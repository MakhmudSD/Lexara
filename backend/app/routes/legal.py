import re
from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.auth import get_current_user
from datetime import datetime
from app.core.entitlements import effective_plan, plan_limit
from app.db.models import TokenUsage
from app.core.dependencies import get_db
from sqlalchemy import or_
from app.db import models
from app.db.models import User

# Matches "KR", "KR-Law", "KR_Civil", "Seoul KR" but not "crank" or "acre"
_KR_PATTERN = re.compile(r"(?<![a-z])kr(?![a-z])", re.IGNORECASE)

router = APIRouter(prefix="/legal", tags=["legal"])


@router.get("/workspaces")
def get_legal_workspaces(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List accessible active law workspaces; a law-related name is not a visibility grant."""
    # Query 1: fetch matching workspaces
    workspaces = db.query(models.Workspace).filter(
        models.Workspace.is_active.is_(True),
        or_(models.Workspace.name.ilike("%law%"),
            models.Workspace.name.ilike("%legal%"),
            models.Workspace.name.ilike("%법%")),
        or_(
            models.Workspace.id.in_(db.query(models.UserWorkspace.workspace_id).filter(
                models.UserWorkspace.user_id == current_user.id)),
            models.Workspace.organization_id.in_(db.query(models.OrganizationMember.organization_id).filter(
                models.OrganizationMember.user_id == current_user.id)),
        )
    ).all()

    # Filter by jurisdiction based on plan: Free/Pro → KR only, Business → all
    plan = effective_plan(current_user)
    if plan != "business":
        workspaces = [
            ws for ws in workspaces
            if any(kw in ws.name.lower() for kw in ["법", "korea", "korean"])
            or _KR_PATTERN.search(ws.name)
        ]

    workspace_ids = [ws.id for ws in workspaces]

    # Query 2: bulk-fetch all ready documents for those workspaces in one shot
    all_docs = db.query(models.Document).filter(
        models.Document.workspace_id.in_(workspace_ids),
        models.Document.status == 'ready',
        models.Document.is_active.is_(True)
    ).all()

    # Group docs by workspace_id in Python (no extra DB round-trips)
    docs_by_workspace = defaultdict(list)
    for doc in all_docs:
        docs_by_workspace[doc.workspace_id].append(doc)

    workspaces_data = []
    for ws in workspaces:
        docs = docs_by_workspace[ws.id]
        workspaces_data.append({
            "id": str(ws.id),
            "name": ws.name,
            "description": ws.description or "",
            "document_count": len(docs),
            "law_count": len(docs),  # same as doc_count for law workspaces
            "documents": [{"id": str(d.id), "filename": d.filename} for d in docs],
        })
    return workspaces_data


@router.get("/quota")
def get_legal_quota(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return the user's legal query usage and limit for the current month."""
    plan = effective_plan(current_user)
    limit = plan_limit(current_user, "monthly_legal_queries")

    now = datetime.utcnow()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    used = (
        db.query(TokenUsage)
        .filter(
            TokenUsage.user_id == str(current_user.id),
            TokenUsage.mode == "legal",
            TokenUsage.timestamp >= month_start,
        )
        .count()
    )

    return {"used": used, "limit": limit, "plan": plan}
