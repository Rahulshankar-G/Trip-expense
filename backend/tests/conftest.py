import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

test_db_dir = Path(tempfile.mkdtemp(prefix="trip-expense-tests-"))
test_db_path = test_db_dir / "database.sqlite"
os.environ["DATABASE_URL"] = f"sqlite:///{test_db_path}"
os.environ["ALLOWED_ORIGINS"] = "http://localhost:5173"

from database import Base, engine
from main import app


@pytest.fixture(scope="session", autouse=True)
def remove_test_database():
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    test_db_path.unlink(missing_ok=True)
    test_db_dir.rmdir()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        yield test_client
        Base.metadata.drop_all(bind=engine)
