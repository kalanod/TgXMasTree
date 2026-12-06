from alembic import op
import sqlalchemy as sa


revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "installation_settings",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("max_upload_bytes", sa.Integer(), nullable=False),
        sa.Column("max_parallel_videos", sa.SmallInteger(), nullable=False),
        sa.Column("s3_credentials", sa.LargeBinary(), nullable=False),
        sa.CheckConstraint("id = 1", name="installation_settings_singleton"),
        sa.CheckConstraint("max_upload_bytes > 0", name="installation_settings_positive_upload"),
        sa.CheckConstraint("max_parallel_videos > 0", name="installation_settings_positive_playback"),
        schema="tgtree",
    )
    op.execute("GRANT SELECT ON tgtree.installation_settings TO tgtree_app")


def downgrade() -> None:
    op.drop_table("installation_settings", schema="tgtree")
