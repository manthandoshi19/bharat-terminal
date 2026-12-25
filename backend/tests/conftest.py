from collections.abc import Generator
import os
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

# Keep the test suite independent of any developer .env file and make the
# required ENVIRONMENT setting explicit before application modules are imported.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["GEMINI_API_KEY"] = ""
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = ""
os.environ["JWT_ALGORITHM"] = "HS256"

import app.models  # noqa: E402  # Registers all ORM models on Base.metadata.
from app.db.base import Base  # noqa: E402
from app.db.session import create_db_engine  # noqa: E402


@pytest.fixture()
def db_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def db_session(db_engine: Engine) -> Generator[Session, None, None]:
    with Session(db_engine) as session:
        yield session
