from alembic import op


revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE admin_attempts (
    user_id BIGINT NOT NULL, 
    failures SMALLINT NOT NULL, 
    expires_at DATETIME NOT NULL, 
    PRIMARY KEY (user_id), 
    CONSTRAINT admin_attempt_valid CHECK (user_id > 0 AND failures BETWEEN 0 AND 5)
)
""")
    op.execute("""
CREATE TABLE bot_configuration (
    id SMALLINT NOT NULL, 
    revision BIGINT NOT NULL, 
    telegram_id BIGINT NOT NULL, 
    username VARCHAR(32) NOT NULL, 
    public_url VARCHAR(2083) NOT NULL, 
    encrypted_token BLOB NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT bot_configuration_singleton CHECK (id = 1), 
    CONSTRAINT bot_configuration_positive_revision CHECK (revision > 0), 
    CONSTRAINT bot_configuration_positive_telegram_id CHECK (telegram_id > 0)
)
""")
    op.execute("""
CREATE TABLE installation_settings (
    id SMALLINT NOT NULL, 
    max_upload_bytes INTEGER NOT NULL, 
    max_parallel_videos SMALLINT NOT NULL, 
    s3_credentials BLOB NOT NULL, 
    capacity SMALLINT DEFAULT 24 NOT NULL, 
    wind_strength SMALLINT DEFAULT 100 NOT NULL, 
    gust_strength SMALLINT DEFAULT 100 NOT NULL, 
    wind_chaos SMALLINT DEFAULT 34 NOT NULL, 
    admin_secret_hash BLOB, 
    room VARCHAR(16) DEFAULT 'soviet' NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT installation_settings_singleton CHECK (id = 1), 
    CONSTRAINT installation_settings_positive_upload CHECK (max_upload_bytes > 0), 
    CONSTRAINT installation_settings_positive_playback CHECK (max_parallel_videos > 0), 
    CONSTRAINT installation_settings_room CHECK (room IN ('soviet', 'modern')), 
    CONSTRAINT installation_settings_scene_range CHECK (capacity BETWEEN 6 AND 24 AND wind_strength BETWEEN 0 AND 200 AND gust_strength BETWEEN 0 AND 200 AND wind_chaos BETWEEN 0 AND 100 AND max_parallel_videos BETWEEN 1 AND 6)
)
""")
    op.execute("""
CREATE TABLE moderation_sessions (
    user_id BIGINT NOT NULL, 
    expires_at DATETIME NOT NULL, 
    PRIMARY KEY (user_id), 
    CONSTRAINT moderation_session_positive_user CHECK (user_id > 0)
)
""")
    op.execute("""
CREATE TABLE retired_media (
    media_id CHAR(32) NOT NULL, 
    retired_at DATETIME NOT NULL, 
    PRIMARY KEY (media_id)
)
""")
    op.execute("""
CREATE TABLE telegram_roles (
    user_id BIGINT NOT NULL, 
    role VARCHAR(16) NOT NULL, 
    PRIMARY KEY (user_id, role), 
    CONSTRAINT telegram_role_valid CHECK (user_id > 0 AND role IN ('admin'))
)
""")
    op.execute("""
CREATE TABLE tree_commands (
    "key" VARCHAR(160) NOT NULL, 
    action VARCHAR(8) NOT NULL, 
    owner_id BIGINT NOT NULL, 
    expected_media_id CHAR(32), 
    result JSON NOT NULL, 
    PRIMARY KEY ("key"), 
    CONSTRAINT tree_command_identity CHECK (owner_id > 0 AND action IN ('put', 'delete', 'moderate'))
)
""")
    op.execute("""
CREATE TABLE tree_slots (
    id SMALLINT NOT NULL, 
    x SMALLINT NOT NULL, 
    y SMALLINT NOT NULL, 
    diameter SMALLINT NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT tree_slot_positive_geometry CHECK (id > 0 AND x > 0 AND y > 0 AND diameter > 0)
)
""")
    op.execute("""
CREATE TABLE tree_state (
    id SMALLINT NOT NULL, 
    revision BIGINT NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT tree_state_singleton CHECK (id = 1 AND revision >= 0)
)
""")
    op.execute("""
CREATE TABLE tree_ornaments (
    owner_id BIGINT NOT NULL, 
    slot_id SMALLINT NOT NULL, 
    media_id CHAR(32) NOT NULL, 
    boomerang_ready BOOLEAN DEFAULT 0 NOT NULL, 
    PRIMARY KEY (owner_id), 
    CONSTRAINT tree_ornament_positive_owner CHECK (owner_id > 0), 
    UNIQUE (slot_id), 
    FOREIGN KEY(slot_id) REFERENCES tree_slots (id), 
    UNIQUE (media_id)
)
""")


def downgrade() -> None:
    op.drop_table("tree_ornaments")
    op.drop_table("tree_state")
    op.drop_table("tree_slots")
    op.drop_table("tree_commands")
    op.drop_table("telegram_roles")
    op.drop_table("retired_media")
    op.drop_table("moderation_sessions")
    op.drop_table("installation_settings")
    op.drop_table("bot_configuration")
    op.drop_table("admin_attempts")
