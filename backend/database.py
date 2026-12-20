import os
from collections.abc import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

load_dotenv()

def normalize_database_url(value: str) -> URL:
    database_url = make_url(value)
    if database_url.drivername in {"postgres", "postgresql", "postgresql+psycopg2"}:
        database_url = database_url.set(drivername="postgresql+psycopg")
    if database_url.host and database_url.host.endswith(".neon.tech"):
        options = dict(database_url.query)
        if options.get("sslmode") == "disable":
            options["sslmode"] = "require"
        else:
            options.setdefault("sslmode", "require")
        database_url = database_url.set(query=options)
    return database_url


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/trip_expense_splitter",
)

engine = create_engine(normalize_database_url(DATABASE_URL), pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(engine, "connect")
def enable_sqlite_foreign_keys(connection, _record):
    if engine.dialect.name == "sqlite":
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


class Base(DeclarativeBase):
    """Declarative base shared by all database models."""


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        yield db
