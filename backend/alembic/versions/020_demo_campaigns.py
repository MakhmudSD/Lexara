"""Add anonymous campaign counters."""
from alembic import op

revision = "020_demo_campaigns"
down_revision = "019"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE demo_campaigns (
        id uuid PRIMARY KEY, label varchar(40) NOT NULL
        CHECK (label ~ '^[a-z0-9][a-z0-9-]{0,39}$'),
        created_at timestamptz NOT NULL DEFAULT now(),
        opens integer NOT NULL DEFAULT 0 CHECK (opens BETWEEN 0 AND 1000000),
        signins integer NOT NULL DEFAULT 0 CHECK (signins BETWEEN 0 AND 1000000)
    )""")


def downgrade():
    op.drop_table("demo_campaigns")
