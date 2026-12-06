import sqlalchemy as sa
from alembic import op


revision = "0005"
down_revision = "0004"
SCHEMA = "tgtree"
SETTINGS = {
    "capacity": "24",
    "wind_strength": "100",
    "gust_strength": "100",
    "wind_chaos": "34",
}


def upgrade() -> None:
    for name, default in SETTINGS.items():
        op.add_column(
            "installation_settings",
            sa.Column(name, sa.SmallInteger(), nullable=False, server_default=default),
            schema=SCHEMA,
        )
    op.add_column("installation_settings", sa.Column("admin_secret_hash", sa.LargeBinary()), schema=SCHEMA)
    op.create_check_constraint(
        "installation_settings_scene_range",
        "installation_settings",
        "capacity BETWEEN 6 AND 24 AND wind_strength BETWEEN 0 AND 200 AND gust_strength BETWEEN 0 AND 200 "
        "AND wind_chaos BETWEEN 0 AND 100 AND max_parallel_videos BETWEEN 1 AND 6",
        schema=SCHEMA,
    )
    op.create_table(
        "telegram_roles",
        sa.Column("user_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("role", sa.String(16), primary_key=True),
        sa.CheckConstraint("user_id > 0 AND role IN ('admin')", name="telegram_role_valid"),
        schema=SCHEMA,
    )
    op.create_table(
        "admin_attempts",
        sa.Column("user_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("failures", sa.SmallInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("user_id > 0 AND failures BETWEEN 0 AND 5", name="admin_attempt_valid"),
        schema=SCHEMA,
    )
    op.execute(
        "GRANT UPDATE (capacity, wind_strength, gust_strength, wind_chaos, max_parallel_videos, admin_secret_hash) "
        "ON tgtree.installation_settings TO tgtree_app"
    )
    op.execute("GRANT SELECT, INSERT ON tgtree.telegram_roles TO tgtree_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON tgtree.admin_attempts TO tgtree_app")


def downgrade() -> None:
    op.execute(
        "REVOKE UPDATE (capacity, wind_strength, gust_strength, wind_chaos, max_parallel_videos, admin_secret_hash) "
        "ON tgtree.installation_settings FROM tgtree_app"
    )
    op.drop_table("admin_attempts", schema=SCHEMA)
    op.drop_table("telegram_roles", schema=SCHEMA)
    op.drop_constraint("installation_settings_scene_range", "installation_settings", type_="check", schema=SCHEMA)
    for name in (*SETTINGS, "admin_secret_hash"):
        op.drop_column("installation_settings", name, schema=SCHEMA)
