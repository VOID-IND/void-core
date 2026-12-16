"""Run against an empty unique void_race_* database, migrated through head and discarded after this test."""
import asyncio
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from test_app_registry import registry
from test_platform_v2 import setup, client, create, batch


@pytest_asyncio.fixture
async def db_sessions(test_database_url):
    if not test_database_url.database.startswith("void_race_"):
        pytest.skip("Needs a separate empty void_race_* database with independent commits")
    engine = create_async_engine(test_database_url)
    try:
        yield async_sessionmaker(bind=engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_two_independent_transactions(registry, monkeypatch):
    installed = await setup(registry, monkeypatch)
    call = client(registry, installed)
    cmd = batch(create("first"))
    a, b = await asyncio.gather(call(cmd), call(cmd))
    assert a == b
    from test_app_runtime import module_url
    from test_app_registry import session_headers

    async def write(index):
        command = batch(dict(create(str(index)), op="replace", **a["changes"][0]), key=f"client-{index}")
        return await registry.client.post(module_url(registry, installed, suffix="/commands"),
            headers=session_headers(registry.administrator), params={"revision":installed["revision"]}, json=command)

    responses = await asyncio.gather(write(1), write(2))
    assert sorted(res.status_code for res in responses) == [200,409]
    assert (await call({"op":"quota"}))["used"]["records"] == 1
