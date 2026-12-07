"""Optional notes on saved reports without a collection."""

import sqlalchemy as sa

from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade():
    op.add_column(
        "user_item_state",
        sa.Column("note", sa.Text(), server_default="", nullable=False),
    )
    op.create_check_constraint(
        "user_item_state_note_len",
        "user_item_state",
        "char_length(note) <= 4000",
    )
    op.add_column(
        "private_telegram_items",
        sa.Column("saved_note", sa.Text(), server_default="", nullable=False),
    )
    op.create_check_constraint(
        "private_telegram_items_saved_note_len",
        "private_telegram_items",
        "char_length(saved_note) <= 4000",
    )


def downgrade():
    op.drop_constraint("private_telegram_items_saved_note_len", "private_telegram_items")
    op.drop_column("private_telegram_items", "saved_note")
    op.drop_constraint("user_item_state_note_len", "user_item_state")
    op.drop_column("user_item_state", "note")
