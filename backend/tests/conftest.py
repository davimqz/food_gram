import os

os.environ.setdefault("POSTGRES_DB", "foodgram_test")

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.database import Base, get_session
from app.main import app

test_engine = create_async_engine(settings.database_url)
TestSessionLocal = async_sessionmaker(
    bind=test_engine, expire_on_commit=False, join_transaction_mode="create_savepoint"
)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _prepare_database():
    if not settings.postgres_db.endswith("_test"):
        raise RuntimeError(
            "POSTGRES_DB must end with _test before creating test tables"
        )
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await test_engine.dispose()


@pytest_asyncio.fixture
async def db_session():
    connection = await test_engine.connect()
    transaction = await connection.begin()
    session = TestSessionLocal(bind=connection)

    yield session

    await session.close()
    await transaction.rollback()
    await connection.close()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession):
    async def override_get_session():
        yield db_session

    app.dependency_overrides[get_session] = override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
