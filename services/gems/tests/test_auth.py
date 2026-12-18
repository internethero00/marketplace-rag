from datetime import timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from conftest import TokenFactory, bearer, generate_private_key

GEM_TYPES_URL = "/api/v1/gem-types"
NEW_GEM_TYPE = {"name": "Ruby"}


async def test_reading_dictionaries_does_not_require_token(client: AsyncClient) -> None:
    response = await client.get(GEM_TYPES_URL)

    assert response.status_code == 200


async def test_request_without_token_is_unauthorized(client: AsyncClient) -> None:
    response = await client.post(GEM_TYPES_URL, json=NEW_GEM_TYPE)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_malformed_token_is_unauthorized(client: AsyncClient) -> None:
    response = await client.post(GEM_TYPES_URL, json=NEW_GEM_TYPE, headers=bearer("not-a-jwt"))

    assert response.status_code == 401


@pytest.mark.parametrize(
    "token_fields",
    [
        pytest.param({"expires_in": timedelta(minutes=-5)}, id="expired"),
        pytest.param({"audience": "another-service"}, id="wrong audience"),
        pytest.param({"issuer": "someone-else"}, id="wrong issuer"),
        pytest.param({"token_type": "refresh"}, id="not an access token"),
        pytest.param({"role": "superuser"}, id="unknown role"),
    ],
)
async def test_invalid_token_is_unauthorized(
    client: AsyncClient,
    make_token: TokenFactory,
    token_fields: dict[str, Any],
) -> None:
    token_arguments = {"role": "admin", **token_fields}
    token = make_token(**token_arguments)

    response = await client.post(GEM_TYPES_URL, json=NEW_GEM_TYPE, headers=bearer(token))

    assert response.status_code == 401


async def test_token_signed_by_another_key_is_unauthorized(
    client: AsyncClient,
    make_token: TokenFactory,
) -> None:
    token = make_token(role="admin", signing_key=generate_private_key())

    response = await client.post(GEM_TYPES_URL, json=NEW_GEM_TYPE, headers=bearer(token))

    assert response.status_code == 401


async def test_regular_user_cannot_change_dictionaries(
    client: AsyncClient,
    make_token: TokenFactory,
) -> None:
    token = make_token(role="user")

    response = await client.post(GEM_TYPES_URL, json=NEW_GEM_TYPE, headers=bearer(token))

    assert response.status_code == 403


async def test_moderator_cannot_change_dictionaries(
    client: AsyncClient,
    make_token: TokenFactory,
) -> None:
    token = make_token(role="moderator")

    response = await client.post(GEM_TYPES_URL, json=NEW_GEM_TYPE, headers=bearer(token))

    assert response.status_code == 403


@pytest.mark.parametrize("status", ["pending", "rejected", "blocked"])
async def test_inactive_admin_cannot_change_dictionaries(
    client: AsyncClient,
    make_token: TokenFactory,
    status: str,
) -> None:
    token = make_token(role="admin", status=status)

    response = await client.post(GEM_TYPES_URL, json=NEW_GEM_TYPE, headers=bearer(token))

    assert response.status_code == 403


async def test_active_admin_can_change_dictionaries(
    client: AsyncClient,
    make_token: TokenFactory,
) -> None:
    token = make_token(role="admin")

    response = await client.post(GEM_TYPES_URL, json=NEW_GEM_TYPE, headers=bearer(token))

    assert response.status_code == 201
