import uuid
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from gems.api.deps import get_token_verifier
from gems.auth.tokens import TokenVerifier
from gems.core.config import get_settings
from gems.db.session import get_session
from gems.main import app
from gems.models import Base

settings = get_settings()
TEST_DATABASE_NAME = f"{settings.postgres_db}_test"


async def create_test_database_if_missing() -> None:
    admin_url = settings.database_url.set(database="postgres")
    admin_engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")

    async with admin_engine.connect() as connection:
        database_exists = await connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": TEST_DATABASE_NAME},
        )
        if not database_exists:
            await connection.execute(text(f'CREATE DATABASE "{TEST_DATABASE_NAME}"'))

    await admin_engine.dispose()


@pytest.fixture(scope="session")
async def test_engine() -> AsyncGenerator[AsyncEngine]:
    await create_test_database_if_missing()

    engine = create_async_engine(settings.database_url.set(database=TEST_DATABASE_NAME))
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)

    yield engine

    await engine.dispose()


@pytest.fixture
async def db_session(test_engine: AsyncEngine) -> AsyncGenerator[AsyncSession]:
    async with test_engine.connect() as connection:
        outer_transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

        yield session

        await session.close()
        await outer_transaction.rollback()


TokenFactory = Callable[..., str]


def generate_private_key() -> RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def public_key_pem(private_key: RSAPrivateKey) -> str:
    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return public_bytes.decode()


@pytest.fixture(scope="session")
def jwt_private_key() -> RSAPrivateKey:
    return generate_private_key()


@pytest.fixture(scope="session")
def token_verifier(jwt_private_key: RSAPrivateKey) -> TokenVerifier:
    return TokenVerifier(
        public_key_pem(jwt_private_key),
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
    )


@pytest.fixture(scope="session")
def make_token(jwt_private_key: RSAPrivateKey) -> TokenFactory:
    def create_token(
        *,
        user_id: uuid.UUID | None = None,
        role: str = "user",
        status: str = "active",
        token_type: str = "access",
        expires_in: timedelta = timedelta(minutes=15),
        issuer: str = settings.jwt_issuer,
        audience: str = settings.jwt_audience,
        signing_key: RSAPrivateKey | None = None,
    ) -> str:
        now = datetime.now(UTC)
        payload: dict[str, Any] = {
            "sub": str(user_id or uuid.uuid4()),
            "role": role,
            "status": status,
            "type": token_type,
            "iss": issuer,
            "aud": audience,
            "iat": now,
            "exp": now + expires_in,
        }
        return jwt.encode(payload, signing_key or jwt_private_key, algorithm="RS256")

    return create_token


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def app_with_test_dependencies(
    db_session: AsyncSession,
    token_verifier: TokenVerifier,
) -> AsyncGenerator[None]:
    async def override_get_session() -> AsyncGenerator[AsyncSession]:
        yield db_session

    def override_get_token_verifier() -> TokenVerifier:
        return token_verifier

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_token_verifier] = override_get_token_verifier

    yield

    app.dependency_overrides.clear()


def open_client(headers: dict[str, str] | None = None) -> AsyncClient:
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test", headers=headers)


@pytest.fixture
async def client(app_with_test_dependencies: None) -> AsyncGenerator[AsyncClient]:
    async with open_client() as test_client:
        yield test_client


@pytest.fixture
async def admin_client(
    app_with_test_dependencies: None,
    make_token: TokenFactory,
) -> AsyncGenerator[AsyncClient]:
    admin_headers = bearer(make_token(role="admin"))
    async with open_client(admin_headers) as test_client:
        yield test_client
