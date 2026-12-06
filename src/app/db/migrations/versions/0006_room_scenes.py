import sqlalchemy as sa
from alembic import op


revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.add_column(
        "installation_settings",
        sa.Column("room", sa.String(16), nullable=False, server_default="soviet"),
        schema="tgtree",
    )
    op.create_check_constraint(
        "installation_settings_room", "installation_settings", "room IN ('soviet', 'modern')", schema="tgtree",
    )
    op.execute("GRANT UPDATE (room) ON tgtree.installation_settings TO tgtree_app")


def downgrade() -> None:
    op.drop_constraint("installation_settings_room", "installation_settings", type_="check", schema="tgtree")
    op.drop_column("installation_settings", "room", schema="tgtree")
