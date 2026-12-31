"""Append-only administration/content audit trail; writes share the mutation transaction."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import DateTime, Integer, String, Text, func, or_, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .main import Base, User, get_db, require_admin

router = APIRouter(tags=["Audit trail"])


class AuditEntry(Base):
    __tablename__ = "audit_trail"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    action: Mapped[str] = mapped_column(String(16), index=True)
    entity_type: Mapped[str] = mapped_column(String(40), index=True)
    entity_id: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text)
    # Deliberately no FK: an immutable snapshot survives account/record deletion.
    actor_id: Mapped[int] = mapped_column(Integer, index=True)
    actor_label: Mapped[str] = mapped_column(String(320))
    actor_role: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


def record_activity(db: Session, actor: User, action: str, entity_type: str,
                    entity_id: int | str, description: str):
    """Never commit here or include passwords, credentials, media or question answers."""
    db.add(AuditEntry(action=action, entity_type=entity_type, entity_id=str(entity_id),
                      description=description, actor_id=actor.id,
                      actor_label=actor.username or actor.email, actor_role=actor.role))


def renamed(old: str | None, new: str) -> str:
    return f'"{old}" → "{new}"' if old is not None and old != new else f'"{new}"'


@router.get("/admin/audit")
def list_audit(
    admin: User = Depends(require_admin), db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
    before_id: int | None = Query(default=None, gt=0),
    action: str | None = Query(default=None, max_length=16),
    entity_type: str | None = Query(default=None, max_length=40),
    q: str | None = Query(default=None, max_length=200),
):
    stmt = select(AuditEntry)
    if before_id is not None:
        stmt = stmt.where(AuditEntry.id < before_id)
    if action:
        stmt = stmt.where(AuditEntry.action == action)
    if entity_type:
        stmt = stmt.where(AuditEntry.entity_type == entity_type)
    if q and q.strip():
        term = q.strip()
        stmt = stmt.where(or_(AuditEntry.description.icontains(term, autoescape=True),
                              AuditEntry.actor_label.icontains(term, autoescape=True),
                              AuditEntry.entity_id == term))
    rows = list(db.scalars(stmt.order_by(AuditEntry.id.desc()).limit(limit + 1)))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {"entries": [{
        "id": r.id, "action": r.action, "entity_type": r.entity_type,
        "entity_id": r.entity_id, "description": r.description,
        "actor_id": r.actor_id, "actor_label": r.actor_label, "actor_role": r.actor_role,
        "created_at": (r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=timezone.utc)).isoformat(),
    } for r in rows], "next_before_id": rows[-1].id if has_more else None}
