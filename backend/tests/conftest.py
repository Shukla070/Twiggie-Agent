"""Test setup: a separate, empty database that is created again for every run."""

import os
import threading
import time

from sqlalchemy import create_engine, make_url, text

from app.config import settings

MAIN_URL = make_url(settings.database_url)
TEST_URL = MAIN_URL.set(database=f"{MAIN_URL.database}_test")
# Must happen before app.db is imported, because that is where the engine is made.
settings.database_url = TEST_URL.render_as_string(hide_password=False)

import pytest  # noqa: E402
import uvicorn  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import limits  # noqa: E402
from app.agent import llm  # noqa: E402
from app.config import PROJECT_ROOT  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    admin = create_engine(MAIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{TEST_URL.database}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{TEST_URL.database}"'))
    admin.dispose()

    os.chdir(PROJECT_ROOT / "backend")
    command.upgrade(Config("alembic.ini"), "head")
    with SessionLocal.begin() as session:
        seed(session)
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def fresh_limits():
    limits._times.clear()
    llm._spent_usd.clear()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def browser():
    """A visitor who is not logged in."""
    return TestClient(app)


@pytest.fixture
def new_client():
    """Make a fresh user with the given profile, already authenticated by token."""

    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=500) -> TestClient:
        client = TestClient(app)
        profile = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
        response = client.post("/api/eval/token", json=profile)
        assert response.status_code == 200, response.text
        client.headers["Authorization"] = f"Bearer {response.json()['token']}"
        return client

    return make


@pytest.fixture(scope="session")
def live_url(database):
    """The real server on a real port, for tests that must go over HTTP."""
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    settings.mcp_url = f"http://127.0.0.1:{port}/mcp"
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def anyio_backend():
    return "asyncio"
