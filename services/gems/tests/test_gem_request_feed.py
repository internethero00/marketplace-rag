import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import TokenFactory, bearer, open_client
from gems.models import GemRequest, GemType, PriceType, RequestStatus
from gems.repositories.gem_request import GemRequestRepository
from gems.schemas.gem_request import GemRequestFeedQuery

FEED_URL = "/api/v1/requests/feed"
BUYER_ID = uuid.uuid4()
SELLER_ID = uuid.uuid4()
NOW = datetime.now(UTC)


@pytest.fixture
async def ruby(db_session: AsyncSession) -> GemType:
    gem_type = GemType(name="Ruby")
    db_session.add(gem_type)
    await db_session.flush()
    return gem_type


@pytest.fixture
async def emerald(db_session: AsyncSession) -> GemType:
    gem_type = GemType(name="Emerald")
    db_session.add(gem_type)
    await db_session.flush()
    return gem_type


@pytest.fixture
def repository(db_session: AsyncSession) -> GemRequestRepository:
    return GemRequestRepository(db_session)


async def add_request(db_session: AsyncSession, gem_type: GemType, **fields: Any) -> GemRequest:
    values: dict[str, Any] = {
        "buyer_id": BUYER_ID,
        "gem_type_id": gem_type.id,
        "created_at": NOW,
        "expires_at": NOW + timedelta(days=30),
        **fields,
    }
    gem_request = GemRequest(**values)
    db_session.add(gem_request)
    await db_session.flush()
    return gem_request


async def feed_ids(repository: GemRequestRepository, **filters: Any) -> list[uuid.UUID]:
    feed_query = GemRequestFeedQuery.model_validate(filters)
    requests = await repository.list_feed(SELLER_ID, feed_query)
    return [gem_request.id for gem_request in requests]


async def test_feed_shows_only_active_unexpired_foreign_requests(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    visible = await add_request(db_session, ruby)
    await add_request(db_session, ruby, status=RequestStatus.CLOSED)
    await add_request(db_session, ruby, status=RequestStatus.BLOCKED)
    await add_request(db_session, ruby, expires_at=NOW - timedelta(minutes=1))
    await add_request(db_session, ruby, buyer_id=SELLER_ID)

    assert await feed_ids(repository) == [visible.id]


async def test_feed_filters_by_gem_type(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
    emerald: GemType,
) -> None:
    ruby_request = await add_request(db_session, ruby)
    await add_request(db_session, emerald)

    assert await feed_ids(repository, gem_type_id=ruby.id) == [ruby_request.id]


async def test_feed_city_filter_ignores_case(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    moscow_request = await add_request(db_session, ruby, city="Moscow")
    await add_request(db_session, ruby, city="Dubai")

    assert await feed_ids(repository, city="moscow") == [moscow_request.id]


@pytest.mark.parametrize(
    ("request_range", "is_visible"),
    [
        pytest.param({"weight_from": "1", "weight_to": "3"}, True, id="contains stone"),
        pytest.param({"weight_from": "3", "weight_to": "5"}, False, id="entirely heavier"),
        pytest.param({"weight_from": "0.5", "weight_to": "1.5"}, False, id="entirely lighter"),
        pytest.param({"weight_from": "2.5"}, True, id="only lower bound below"),
        pytest.param({"weight_to": "2"}, True, id="only upper bound above"),
        pytest.param({"weight_to": "1"}, False, id="only upper bound below"),
        pytest.param({}, True, id="any weight"),
    ],
)
async def test_feed_weight_filter_matches_overlapping_ranges(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
    request_range: dict[str, str],
    is_visible: bool,
) -> None:
    range_values = {name: Decimal(value) for name, value in request_range.items()}
    gem_request = await add_request(db_session, ruby, **range_values)

    found_ids = await feed_ids(repository, weight_min="2", weight_max="2.5")

    assert (gem_request.id in found_ids) is is_visible


async def test_feed_price_filter_respects_price_type(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    total_budget = await add_request(
        db_session,
        ruby,
        price_type=PriceType.TOTAL,
        price_to=Decimal("2000"),
    )
    await add_request(db_session, ruby, price_type=PriceType.PER_CARAT, price_to=Decimal("2000"))
    await add_request(db_session, ruby, price_type=PriceType.TOTAL, price_to=Decimal("500"))

    found_ids = await feed_ids(repository, price_type="total", price_min="1800")

    assert found_ids == [total_budget.id]


async def test_feed_sorting(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    old_cheap = await add_request(
        db_session,
        ruby,
        created_at=NOW - timedelta(days=2),
        expires_at=NOW + timedelta(days=1),
        price_to=Decimal("100"),
    )
    new_rich = await add_request(
        db_session,
        ruby,
        created_at=NOW,
        expires_at=NOW + timedelta(days=20),
        price_to=Decimal("9000"),
    )
    no_budget = await add_request(
        db_session,
        ruby,
        created_at=NOW - timedelta(days=1),
        expires_at=NOW + timedelta(days=10),
    )

    assert await feed_ids(repository, sort="newest") == [new_rich.id, no_budget.id, old_cheap.id]
    assert await feed_ids(repository, sort="expiring_soon") == [
        old_cheap.id,
        no_budget.id,
        new_rich.id,
    ]
    assert await feed_ids(repository, sort="budget_desc", price_type="total") == [
        new_rich.id,
        old_cheap.id,
        no_budget.id,
    ]


async def test_budget_sort_compares_only_requests_with_same_price_type(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    small_total = await add_request(
        db_session,
        ruby,
        price_type=PriceType.TOTAL,
        price_to=Decimal("500"),
    )
    big_total = await add_request(
        db_session,
        ruby,
        price_type=PriceType.TOTAL,
        price_to=Decimal("3000"),
    )
    await add_request(
        db_session,
        ruby,
        price_type=PriceType.PER_CARAT,
        price_to=Decimal("2000"),
    )

    found_ids = await feed_ids(repository, sort="budget_desc", price_type="total")

    assert found_ids == [big_total.id, small_total.id]


async def test_feed_count_ignores_pagination(
    db_session: AsyncSession,
    repository: GemRequestRepository,
    ruby: GemType,
) -> None:
    for _ in range(3):
        await add_request(db_session, ruby)
    feed_query = GemRequestFeedQuery.model_validate({"limit": 1})

    requests = await repository.list_feed(SELLER_ID, feed_query)
    total = await repository.count_feed(SELLER_ID, feed_query)

    assert len(requests) == 1
    assert total == 3


@pytest.fixture
async def seller_client(
    app_with_test_dependencies: None,
    make_token: TokenFactory,
) -> AsyncGenerator[AsyncClient]:
    async with open_client(bearer(make_token(user_id=SELLER_ID))) as test_client:
        yield test_client


async def test_feed_api_returns_page_and_hides_buyer(
    db_session: AsyncSession,
    seller_client: AsyncClient,
    ruby: GemType,
) -> None:
    await add_request(db_session, ruby, hide_profile=True)
    await add_request(db_session, ruby, hide_profile=False)

    response = await seller_client.get(FEED_URL, params={"gem_type_id": str(ruby.id)})

    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 2
    buyer_ids = sorted(str(item["buyer_id"]) for item in page["items"])
    assert buyer_ids == sorted([str(BUYER_ID), "None"])


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"weight_min": "3", "weight_max": "1"}, id="inverted weight"),
        pytest.param({"price_min": "100"}, id="price without price type"),
        pytest.param({"sort": "budget_desc"}, id="budget sort without price type"),
        pytest.param({"sort": "cheapest"}, id="unknown sort"),
        pytest.param({"limit": "500"}, id="too large limit"),
        pytest.param({"colour": "red"}, id="unknown parameter"),
    ],
)
async def test_feed_api_rejects_invalid_query(
    seller_client: AsyncClient,
    params: dict[str, str],
) -> None:
    response = await seller_client.get(FEED_URL, params=params)

    assert response.status_code == 422


async def test_feed_requires_token(client: AsyncClient) -> None:
    response = await client.get(FEED_URL)

    assert response.status_code == 401
