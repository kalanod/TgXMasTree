from alembic import context

from app.db.models import Base
from app.utils.Settings import SCHEMA


connection = context.config.attributes["connection"]
context.configure(
    connection=connection,
    target_metadata=Base.metadata,
    include_schemas=True,
    version_table_schema=None if connection.dialect.name == "sqlite" else SCHEMA,
)

with context.begin_transaction():
    context.run_migrations()
