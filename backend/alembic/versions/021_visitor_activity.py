"""Bounded, anonymous public landing activity (no user/session identity)."""
from alembic import op
import sqlalchemy as sa

revision = "021_visitor_activity"
down_revision = "020_demo_campaigns"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "visitor_activity",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("visited_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("path", sa.String(1), nullable=False),
        sa.Column("source", sa.String(24), nullable=False),
        sa.Column("country", sa.String(2), nullable=True),
        sa.Column("network", sa.String(48), nullable=True),
        sa.CheckConstraint("path = '/'", name="visitor_public_path"),
        sa.CheckConstraint("source IN ('direct-or-unknown','other-external','github.com','linkedin.com','mail.google.com','google.com','bing.com','hh.uz','hh.ru','t.me','wellfound.com')", name="visitor_source_allowlist"),
    )
    op.create_index("ix_visitor_activity_time", "visitor_activity", ["visited_at"])


def downgrade():
    op.drop_index("ix_visitor_activity_time", table_name="visitor_activity")
    op.drop_table("visitor_activity")
