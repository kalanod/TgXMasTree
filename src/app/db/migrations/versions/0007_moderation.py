import sqlalchemy as sa
from alembic import op


revision = "0007"
down_revision = "0006"
SCHEMA = "tgtree"


def upgrade() -> None:
    op.create_table(
        "moderation_sessions",
        sa.Column("user_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("user_id > 0", name="moderation_session_positive_user"),
        schema=SCHEMA,
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON tgtree.moderation_sessions TO tgtree_app")
    op.drop_constraint("tree_command_identity", "tree_commands", type_="check", schema=SCHEMA)
    op.alter_column("tree_commands", "action", type_=sa.String(8), schema=SCHEMA)
    op.create_check_constraint(
        "tree_command_identity", "tree_commands",
        "owner_id > 0 AND action IN ('put', 'delete', 'moderate')", schema=SCHEMA,
    )


def downgrade() -> None:
    op.execute("DELETE FROM tgtree.tree_commands WHERE action = 'moderate'")
    op.drop_constraint("tree_command_identity", "tree_commands", type_="check", schema=SCHEMA)
    op.alter_column("tree_commands", "action", type_=sa.String(6), schema=SCHEMA)
    op.create_check_constraint(
        "tree_command_identity", "tree_commands", "owner_id > 0 AND action IN ('put', 'delete')", schema=SCHEMA,
    )
    op.drop_table("moderation_sessions", schema=SCHEMA)
