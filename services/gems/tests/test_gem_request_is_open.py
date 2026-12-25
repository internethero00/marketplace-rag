import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import TokenFactory, bearer, open_client
from gems.models import GemRequest, GemType, RequestStatus

BUYER_ID = uuid.uuid4()
SELLER_ID = uuid.uuid4()
REQUESTS_URL = "/api/v1/requests"
IN_FUTURE = timedelta(days=1)
IN_PAST = timedelta(minutes=-1)


@pytest.fixture
async def ruby(db_session: AsyncSession) -> GemType:
    gem_type = GemType(name="Ruby")
    db_session.add(gem_type)
    await db_session.flush()
    return gem_type


async def add_request(
    db_session: AsyncSession,
    gem_type: GemType,
    status: RequestStatus,
    expires_in: timedelta,
) -> GemRequest:
    gem_request = GemRequest(
        buyer_id=BUYER_ID,
        gem_type_id=gem_type.id,
        status=status,
        expires_at=datetime.now(UTC) + expires_in,
    )
    db_session.add(gem_request)
    await db_session.flush()
    return gem_request


OPEN_CASES = [
    pytest.param(RequestStatus.ACTIVE, IN_FUTURE, True, id="active and not expired"),
    pytest.param(RequestStatus.ACTIVE, IN_PAST, False, id="active but expired"),
    pytest.param(RequestStatus.CLOSED, IN_FUTURE, False, id="closed"),
    pytest.param(RequestStatus.BLOCKED, IN_FUTURE, False, id="blocked"),
    pytest.param(RequestStatus.EXPIRED, IN_PAST, False, id="marked expired"),
]


@pytest.mark.parametrize(("status", "expires_in", "expected_open"), OPEN_CASES)
async def test_is_open_in_python(
    db_session: AsyncSession,
    ruby: GemType,
    status: RequestStatus,
    expires_in: timedelta,
    expected_open: bool,
) -> None:
    gem_request = await add_request(db_session, ruby, status, expires_in)

    assert gem_request.is_open is expected_open


@pytest.mark.parametrize(("status", "expires_in", "expected_open"), OPEN_CASES)
async def test_is_open_in_sql(
    db_session: AsyncSession,
    ruby: GemType,
    status: RequestStatus,
    expires_in: timedelta,
    expected_open: bool,
) -> None:
    gem_request = await add_request(db_session, ruby, status, expires_in)

    query = select(GemRequest.id).where(GemRequest.id == gem_request.id, GemRequest.is_open)
    found_id = await db_session.scalar(query)

    assert (found_id is not None) is expected_open


@pytest.fixture
async def seller_client(
    app_with_test_dependencies: None,
    make_token: TokenFactory,
) -> AsyncGenerator[AsyncClient]:
    async with open_client(bearer(make_token(user_id=SELLER_ID))) as test_client:
        yield test_client


@pytest.fixture
async def buyer_client(
    app_with_test_dependencies: None,
    make_token: TokenFactory,
) -> AsyncGenerator[AsyncClient]:
    async with open_client(bearer(make_token(user_id=BUYER_ID))) as test_client:
        yield test_client


async def test_expired_request_is_hidden_from_other_users_by_id(
    db_session: AsyncSession,
    seller_client: AsyncClient,
    ruby: GemType,
) -> None:
    expired_request = await add_request(db_session, ruby, RequestStatus.ACTIVE, IN_PAST)

    response = await seller_client.get(f"{REQUESTS_URL}/{expired_request.id}")

    assert response.status_code == 404


async def test_owner_still_sees_own_expired_request(
    db_session: AsyncSession,
    buyer_client: AsyncClient,
    ruby: GemType,
) -> None:
    expired_request = await add_request(db_session, ruby, RequestStatus.ACTIVE, IN_PAST)

    response = await buyer_client.get(f"{REQUESTS_URL}/{expired_request.id}")

    assert response.status_code == 200
