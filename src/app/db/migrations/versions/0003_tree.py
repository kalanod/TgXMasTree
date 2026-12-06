import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB


revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.create_table(
        "tree_state",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("id = 1 AND revision >= 0", name="tree_state_singleton"),
        schema="tgtree",
    )
    op.create_table(
        "tree_slots",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("x", sa.SmallInteger(), nullable=False),
        sa.Column("y", sa.SmallInteger(), nullable=False),
        sa.Column("diameter", sa.SmallInteger(), nullable=False),
        sa.CheckConstraint("id > 0 AND x > 0 AND y > 0 AND diameter > 0", name="tree_slot_positive_geometry"),
        schema="tgtree",
    )
    op.create_table(
        "tree_ornaments",
        sa.Column("owner_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("slot_id", sa.SmallInteger(), sa.ForeignKey("tgtree.tree_slots.id"), nullable=False, unique=True),
        sa.Column("media_id", sa.Uuid(), nullable=False, unique=True),
        sa.CheckConstraint("owner_id > 0", name="tree_ornament_positive_owner"),
        schema="tgtree",
    )
    op.create_table(
        "tree_commands",
        sa.Column("key", sa.String(160), primary_key=True),
        sa.Column("action", sa.String(6), nullable=False),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("expected_media_id", sa.Uuid()),
        sa.Column("result", JSONB(), nullable=False),
        sa.CheckConstraint("owner_id > 0 AND action IN ('put', 'delete')", name="tree_command_identity"),
        schema="tgtree",
    )
    op.create_table(
        "retired_media",
        sa.Column("media_id", sa.Uuid(), primary_key=True),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=False),
        schema="tgtree",
    )
    op.execute("GRANT SELECT, UPDATE ON tgtree.tree_state TO tgtree_app")
    op.execute("GRANT SELECT ON tgtree.tree_slots TO tgtree_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON tgtree.tree_ornaments TO tgtree_app")
    op.execute("GRANT SELECT, INSERT ON tgtree.tree_commands TO tgtree_app")
    op.execute("GRANT SELECT, INSERT, DELETE ON tgtree.retired_media TO tgtree_app")


def downgrade() -> None:
    for table in ("retired_media", "tree_commands", "tree_ornaments", "tree_slots", "tree_state"):
        op.drop_table(table, schema="tgtree")
