import os
from pathlib import Path
import sys

import pytest
import pytest_asyncio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def test_database_url():
    """Database integration tests require an explicitly configured local test database."""
    from sqlalchemy.engine import make_url

    raw_url = os.getenv("VOID_TEST_DATABASE_URL")
    if not raw_url:
        pytest.skip("Set VOID_TEST_DATABASE_URL to a disposable local PostgreSQL database.")

    url = make_url(raw_url)
    host = url.query.get("host", url.host)
    if (
        url.drivername != "postgresql+asyncpg"
        or not isinstance(host, str)
        or (host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("/"))
        or set(url.query) - {"host", "port"}
    ):
        pytest.fail("VOID_TEST_DATABASE_URL must use asyncpg and a local socket or loopback host.")
    return url


@pytest_asyncio.fixture
async def db_sessions(test_database_url):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(test_database_url)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                yield async_sessionmaker(
                    bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
                )
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def local_api_client(db_sessions):
    from httpx import ASGITransport, AsyncClient

    from src.core.database import get_db
    from src.main import app

    async def override_db():
        async with db_sessions() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client
    finally:
        del app.dependency_overrides[get_db]
