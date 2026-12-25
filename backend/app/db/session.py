from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


def _is_sqlite_url(database_url: str) -> bool:
    return make_url(database_url).get_backend_name() == "sqlite"


def _is_sqlite_memory_url(database_url: str) -> bool:
    url = make_url(database_url)
    database = url.database
    if database in (None, "", ":memory:"):
        return True
    if url.query.get("mode") == "memory":
        return True
    return database.startswith("file::memory:")


def configure_sqlite_wal(db_engine: Engine, database_url: str) -> None:
    """Enable SQLite WAL journaling for file-backed databases.

    WAL mode is persistent for the database file and allows readers and a
    writer to proceed concurrently. It is not applicable to in-memory SQLite
    databases, which are skipped.
    """
    if not _is_sqlite_url(database_url) or _is_sqlite_memory_url(database_url):
        return
    with db_engine.connect() as connection:
        current_mode = connection.exec_driver_sql("PRAGMA journal_mode").scalar()
        if str(current_mode).lower() != "wal":
            connection.exec_driver_sql("PRAGMA journal_mode=WAL")


def create_db_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a configured SQLAlchemy engine for the given database URL.

    * ``pool_pre_ping`` keeps connections healthy for a future PostgreSQL move.
    * SQLite connections enable foreign-key enforcement (every connection) and
      a busy timeout, and file-backed SQLite databases are switched to WAL mode
      during engine/database initialisation.
    """
    is_sqlite = _is_sqlite_url(database_url)
    connect_args: dict[str, object] = {}
    if is_sqlite:
        connect_args["check_same_thread"] = False

    db_engine = create_engine(
        database_url,
        echo=echo,
        hide_parameters=True,
        pool_pre_ping=True,
        connect_args=connect_args,
    )

    if is_sqlite:

        @event.listens_for(db_engine, "connect")
        def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

        configure_sqlite_wal(db_engine, database_url)

    return db_engine


engine = create_db_engine(settings.database_url, echo=settings.sql_echo)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session per request."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
