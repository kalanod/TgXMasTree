import sqlalchemy as sa
from alembic import op


revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "bot_configuration",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(32), nullable=False),
        sa.Column("public_url", sa.String(2083), nullable=False),
        sa.Column("encrypted_token", sa.LargeBinary(), nullable=False),
        sa.CheckConstraint("id = 1", name="bot_configuration_singleton"),
        sa.CheckConstraint("revision > 0", name="bot_configuration_positive_revision"),
        sa.CheckConstraint("telegram_id > 0", name="bot_configuration_positive_telegram_id"),
        schema="tgtree",
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON tgtree.bot_configuration TO tgtree_app")


def downgrade() -> None:
    op.drop_table("bot_configuration", schema="tgtree")
