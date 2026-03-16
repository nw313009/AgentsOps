"""
Test infrastructure — async DB fixtures with per-test table truncation.

Requires the main Postgres container to be running (docker compose up postgres).
Creates and uses a separate `agentsops_test` database.
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.models import Base

TEST_DB_NAME = "agentsops_test"
BASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://agentsops:agentsops@localhost:5432/agentsops",
)
ADMIN_URL = BASE_URL.rsplit("/", 1)[0] + "/postgres"
TEST_URL = BASE_URL.rsplit("/", 1)[0] + f"/{TEST_DB_NAME}"

ALL_TABLES = [
    "run_events",
    "artifacts",
    "observer_reports",
    "context_packs",
    "memory_items",
    "attempts",
    "runs",
]

_test_engine = None


@pytest.fixture(scope="session")
async def _create_test_db():
    """Create the test database once per session."""
    from sqlalchemy.ext.asyncio import create_async_engine as _cae

    admin_engine = _cae(ADMIN_URL, isolation_level="AUTOCOMMIT")
    async with admin_engine.connect() as conn:
        await conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB_NAME}"))
        await conn.execute(text(f"CREATE DATABASE {TEST_DB_NAME}"))
    await admin_engine.dispose()

    yield


@pytest.fixture(scope="session")
async def db_engine(_create_test_db):
    """Engine scoped to the full test session; creates all tables once."""
    global _test_engine
    engine = create_async_engine(TEST_URL, echo=False, pool_size=5, max_overflow=10)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    from app.db.session import init_db
    init_db(TEST_URL)

    _test_engine = engine
    yield engine
    await engine.dispose()
    _test_engine = None


@pytest.fixture(scope="session")
async def _session_factory(db_engine):
    return async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture()
async def db_session(_session_factory) -> AsyncGenerator[AsyncSession, None]:
    """Per-test session. Truncates all tables after the test completes."""
    session = _session_factory()
    try:
        yield session
    finally:
        await session.close()
        async with _session_factory() as cleanup_session:
            for table in ALL_TABLES:
                await cleanup_session.execute(text(f"TRUNCATE TABLE {table} CASCADE"))
            await cleanup_session.commit()


@pytest.fixture()
async def client(db_session, _session_factory) -> AsyncGenerator[AsyncClient, None]:
    """httpx AsyncClient wired to the FastAPI app with a per-request test session."""
    from app.db.session import get_session
    from app.main import app

    async def _override_session():
        async with _session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = _override_session

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c

    app.dependency_overrides.clear()
