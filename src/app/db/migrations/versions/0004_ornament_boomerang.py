import sqlalchemy as sa
from alembic import op


revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.add_column(
        "tree_ornaments", sa.Column("boomerang_ready", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="tgtree",
    )


def downgrade() -> None:
    op.drop_column("tree_ornaments", "boomerang_ready", schema="tgtree")
