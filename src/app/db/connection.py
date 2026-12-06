from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session

from app.utils.Settings import SCHEMA


def connect_database(url: URL) -> Engine:
    return create_engine(
        url,
        connect_args={"connect_timeout": 2},
        pool_pre_ping=True,
        hide_parameters=True,
    )


def connect_sqlite(path: Path) -> Engine:
    engine = create_engine(
        URL.create("sqlite", database=str(path)),
        connect_args={"timeout": 10},
        hide_parameters=True,
        execution_options={"schema_translate_map": {SCHEMA: None}},
    )

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def insert_for(bind):
    dialect = bind.get_bind().dialect if isinstance(bind, Session) else bind.dialect
    return sqlite_insert if dialect.name == "sqlite" else postgres_insert


@contextmanager
def write_session(engine: Engine):
    with Session(engine) as session, session.begin():
        if engine.dialect.name == "sqlite":
            # Lock before reading, so SQLite writers cannot race on capacity or moderation.
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        yield session
