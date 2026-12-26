import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from gems.models import GemRequest, GemType, RequestStatus
from gems.repositories.gem_request import GemRequestRepository

BUYER_ID = uuid.uuid4()
OTHER_BUYER_ID = uuid.uuid4()
NOW = datetime.now(UTC)


@pytest.fixture
async def ruby(db_session: AsyncSession) -> GemType:
    gem_type = GemType(name="Ruby")
    db_session.add(gem_type)
    await db_session.flush()
    return gem_type


@pytest.fixture
def repository(db_session: AsyncSession) -> GemRequestRepository:
    return GemRequestRepository(db_session)


def make_request(
    gem_type: GemType,
    buyer_id: uuid.UUID = BUYER_ID,
    status: RequestStatus = RequestStatus.ACTIVE,
    created_minutes_ago: int = 0,
) -> GemRequest:
    return GemRequest(
        buyer_id=buyer_id,
        gem_type_id=gem_type.id,
        status=status,
        created_at=NOW - timedelta(minutes=created_minutes_ago),
        expires_at=NOW + timedelta(days=30),
    )


async def test_get_returns_request_with_gem_type(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    gem_request = make_request(ruby)
    repository.add(gem_request)
    await db_session.flush()
    db_session.expunge_all()

    found_request = await repository.get(gem_request.id)

    assert found_request is not None
    assert found_request.gem_type.name == "Ruby"


async def test_get_returns_none_for_unknown_id(repository: GemRequestRepository) -> None:
    assert await repository.get(uuid.uuid4()) is None


async def test_list_by_buyer_returns_only_own_requests_newest_first(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    oldest = make_request(ruby, created_minutes_ago=30)
    newest = make_request(ruby, created_minutes_ago=10)
    foreign = make_request(ruby, buyer_id=OTHER_BUYER_ID)
    db_session.add_all([oldest, newest, foreign])
    await db_session.flush()

    requests = await repository.list_by_buyer(BUYER_ID, status=None, limit=10, offset=0)

    assert [gem_request.id for gem_request in requests] == [newest.id, oldest.id]


async def test_list_by_buyer_filters_by_status(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    active = make_request(ruby)
    closed = make_request(ruby, status=RequestStatus.CLOSED)
    db_session.add_all([active, closed])
    await db_session.flush()

    requests = await repository.list_by_buyer(
        BUYER_ID,
        status=RequestStatus.CLOSED,
        limit=10,
        offset=0,
    )

    assert [gem_request.id for gem_request in requests] == [closed.id]


async def test_list_by_buyer_paginates_and_count_ignores_pagination(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    db_session.add_all(
        [make_request(ruby, created_minutes_ago=minutes) for minutes in range(5)],
    )
    db_session.add(make_request(ruby, buyer_id=OTHER_BUYER_ID))
    await db_session.flush()

    second_page = await repository.list_by_buyer(BUYER_ID, status=None, limit=2, offset=2)
    total = await repository.count_by_buyer(BUYER_ID, status=None)

    assert len(second_page) == 2
    assert total == 5


async def test_count_by_buyer_respects_status(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    db_session.add_all([make_request(ruby), make_request(ruby, status=RequestStatus.EXPIRED)])
    await db_session.flush()

    assert await repository.count_by_buyer(BUYER_ID, status=RequestStatus.ACTIVE) == 1
    assert await repository.count_by_buyer(uuid.uuid4(), status=None) == 0
