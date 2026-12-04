"""
Pytest Configuration & Fixtures for CampaignIQ (FastAPI)
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Ensure isolated temporary SQLite database for automated test execution
temp_dir = tempfile.gettempdir()
test_db_path = Path(temp_dir) / "campaigniq_fastapi_test_isolated.db"
if test_db_path.exists():
    try:
        test_db_path.unlink()
    except Exception:
        pass

os.environ["DATABASE_URL"] = f"sqlite:///{test_db_path.resolve()}"

# Ensure backend directory is in Python path for all tests
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed_data import seed_database  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_test_environment():
    """Initializes tables and seeds test benchmark data in isolated test database."""
    init_db()
    seed_database()
    yield
    engine.dispose()
    try:
        if test_db_path.exists():
            test_db_path.unlink()
    except Exception:
        pass


@pytest.fixture
def client():
    """Provides unauthenticated FastAPI TestClient with lifespan initialized."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def leader_client():
    """Provides FastAPI TestClient authenticated as Team Leader."""
    with TestClient(app) as test_client:
        res = test_client.post("/api/auth/login", json={"username": "leader", "password": "leader123"})
        assert res.status_code == 200
        yield test_client


@pytest.fixture
def agent_client():
    """Provides FastAPI TestClient authenticated as Calling Agent (agent1)."""
    with TestClient(app) as test_client:
        res = test_client.post("/api/auth/login", json={"username": "agent1", "password": "agent123"})
        assert res.status_code == 200
        yield test_client


@pytest.fixture
def agent2_client():
    """Provides FastAPI TestClient authenticated as Calling Agent (agent2)."""
    with TestClient(app) as test_client:
        res = test_client.post("/api/auth/login", json={"username": "agent2", "password": "agent123"})
        assert res.status_code == 200
        yield test_client


@pytest.fixture
def db_session():
    """Provides isolated database session for tests."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
