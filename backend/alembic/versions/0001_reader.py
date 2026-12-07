"""Initial authenticated reader schema, frozen at release 0.1."""

import json
from pathlib import Path

import sqlalchemy as sa

from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    statements = json.loads(Path(__file__).with_name("schema_v1.json").read_text(encoding="utf-8"))
    for statement in statements:
        op.execute(sa.text(statement))


def downgrade():
    raise RuntimeError("Destructive downgrade disabled; restore an isolated verified backup")
