import uuid
from collections.abc import AsyncGenerator
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import TokenFactory, bearer, open_client
from gems.models import GemColor, GemType

REQUESTS_URL = "/api/v1/requests"
MY_REQUESTS_URL = f"{REQUESTS_URL}/my"
BUYER_ID = uuid.uuid4()
SELLER_ID = uuid.uuid4()


@pytest.fixture
async def ruby(db_session: AsyncSession) -> GemType:
    gem_type = GemType(name="Ruby", colors=[GemColor(name="Red")])
    db_session.add(gem_type)
    await db_session.flush()
    return gem_type


@pytest.fixture
async def buyer_client(
    app_with_test_dependencies: None,
    make_token: TokenFactory,
) -> AsyncGenerator[AsyncClient]:
    async with open_client(bearer(make_token(user_id=BUYER_ID))) as test_client:
        yield test_client


@pytest.fixture
async def seller_client(
    app_with_test_dependencies: None,
    make_token: TokenFactory,
) -> AsyncGenerator[AsyncClient]:
    async with open_client(bearer(make_token(user_id=SELLER_ID))) as test_client:
        yield test_client


async def create_request(client: AsyncClient, gem_type: GemType, **fields: Any) -> dict[str, Any]:
    response = await client.post(REQUESTS_URL, json={"gem_type_id": str(gem_type.id), **fields})
    assert response.status_code == 201, response.text
    created_request: dict[str, Any] = response.json()
    return created_request


async def test_create_request_returns_nested_dictionaries(
    buyer_client: AsyncClient,
    ruby: GemType,
) -> None:
    created = await create_request(
        buyer_client,
        ruby,
        color_id=str(ruby.colors[0].id),
        weight_from="1.5",
        weight_to="3",
    )

    assert created["buyer_id"] == str(BUYER_ID)
    assert created["status"] == "active"
    assert created["gem_type"]["name"] == "Ruby"
    assert created["color"]["name"] == "Red"
    assert created["weight_from"] == "1.50"


async def test_create_request_requires_token(client: AsyncClient, ruby: GemType) -> None:
    response = await client.post(REQUESTS_URL, json={"gem_type_id": str(ruby.id)})

    assert response.status_code == 401


async def test_inactive_user_cannot_create_request(
    client: AsyncClient,
    make_token: TokenFactory,
    ruby: GemType,
) -> None:
    response = await client.post(
        REQUESTS_URL,
        json={"gem_type_id": str(ruby.id)},
        headers=bearer(make_token(status="pending")),
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "invalid_fields",
    [
        pytest.param({"gem_type_id": str(uuid.uuid4())}, id="unknown gem type"),
        pytest.param({"weight_from": "5", "weight_to": "1"}, id="inverted range"),
        pytest.param({"buyer_id": str(uuid.uuid4())}, id="buyer id from body"),
    ],
)
async def test_create_request_rejects_invalid_data(
    buyer_client: AsyncClient,
    ruby: GemType,
    invalid_fields: dict[str, Any],
) -> None:
    body = {"gem_type_id": str(ruby.id), **invalid_fields}

    response = await buyer_client.post(REQUESTS_URL, json=body)

    assert response.status_code == 422


async def test_list_my_requests_returns_page_of_own_requests(
    buyer_client: AsyncClient,
    seller_client: AsyncClient,
    ruby: GemType,
) -> None:
    for _ in range(3):
        await create_request(buyer_client, ruby)
    await create_request(seller_client, ruby)

    response = await buyer_client.get(MY_REQUESTS_URL, params={"limit": 2})

    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 3
    assert page["limit"] == 2
    assert page["offset"] == 0
    assert len(page["items"]) == 2


async def test_list_my_requests_filters_by_status(
    buyer_client: AsyncClient,
    ruby: GemType,
) -> None:
    created = await create_request(buyer_client, ruby)
    await create_request(buyer_client, ruby)
    await buyer_client.post(f"{REQUESTS_URL}/{created['id']}/close")

    response = await buyer_client.get(MY_REQUESTS_URL, params={"status": "closed"})

    page = response.json()
    assert page["total"] == 1
    assert page["items"][0]["id"] == created["id"]


async def test_list_my_requests_rejects_too_large_limit(buyer_client: AsyncClient) -> None:
    response = await buyer_client.get(MY_REQUESTS_URL, params={"limit": 1000})

    assert response.status_code == 422


async def test_seller_sees_active_request_without_hidden_buyer(
    buyer_client: AsyncClient,
    seller_client: AsyncClient,
    ruby: GemType,
) -> None:
    created = await create_request(buyer_client, ruby, hide_profile=True)

    response = await seller_client.get(f"{REQUESTS_URL}/{created['id']}")

    assert response.status_code == 200
    assert response.json()["buyer_id"] is None


async def test_owner_sees_own_buyer_id_even_when_hidden(
    buyer_client: AsyncClient,
    ruby: GemType,
) -> None:
    created = await create_request(buyer_client, ruby, hide_profile=True)

    response = await buyer_client.get(f"{REQUESTS_URL}/{created['id']}")

    assert response.json()["buyer_id"] == str(BUYER_ID)


async def test_closed_request_is_hidden_from_other_users(
    buyer_client: AsyncClient,
    seller_client: AsyncClient,
    ruby: GemType,
) -> None:
    created = await create_request(buyer_client, ruby)
    await buyer_client.post(f"{REQUESTS_URL}/{created['id']}/close")

    seller_response = await seller_client.get(f"{REQUESTS_URL}/{created['id']}")
    owner_response = await buyer_client.get(f"{REQUESTS_URL}/{created['id']}")

    assert seller_response.status_code == 404
    assert owner_response.status_code == 200


async def test_update_request_changes_fields(buyer_client: AsyncClient, ruby: GemType) -> None:
    created = await create_request(buyer_client, ruby, city="Moscow")

    response = await buyer_client.patch(
        f"{REQUESTS_URL}/{created['id']}",
        json={"city": "Dubai"},
    )

    assert response.status_code == 200
    assert response.json()["city"] == "Dubai"


async def test_other_user_cannot_update_or_close_request(
    buyer_client: AsyncClient,
    seller_client: AsyncClient,
    ruby: GemType,
) -> None:
    created = await create_request(buyer_client, ruby)
    request_url = f"{REQUESTS_URL}/{created['id']}"

    update_response = await seller_client.patch(request_url, json={"city": "Dubai"})
    close_response = await seller_client.post(f"{request_url}/close")

    assert update_response.status_code == 403
    assert close_response.status_code == 403


async def test_close_request_twice_returns_conflict(
    buyer_client: AsyncClient,
    ruby: GemType,
) -> None:
    created = await create_request(buyer_client, ruby)
    close_url = f"{REQUESTS_URL}/{created['id']}/close"

    first_response = await buyer_client.post(close_url)
    second_response = await buyer_client.post(close_url)

    assert first_response.status_code == 200
    assert first_response.json()["status"] == "closed"
    assert second_response.status_code == 409


async def test_unknown_request_returns_not_found(buyer_client: AsyncClient) -> None:
    response = await buyer_client.get(f"{REQUESTS_URL}/{uuid.uuid4()}")

    assert response.status_code == 404
