from typing import Any

from httpx import AsyncClient

SHAPES_URL = "/api/v1/shapes"


async def create_shape(admin_client: AsyncClient, **fields: Any) -> dict[str, Any]:
    payload = {"name": "Heart", **fields}
    response = await admin_client.post(SHAPES_URL, json=payload)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def test_create_shape(admin_client: AsyncClient) -> None:
    shape = await create_shape(admin_client, icon_url="https://cdn.example.com/heart.svg")

    assert shape["name"] == "Heart"
    assert shape["icon_url"] == "https://cdn.example.com/heart.svg"
    assert shape["is_active"] is True


async def test_create_duplicate_shape_returns_conflict(admin_client: AsyncClient) -> None:
    await create_shape(admin_client)

    response = await admin_client.post(SHAPES_URL, json={"name": "Heart"})

    assert response.status_code == 409


async def test_update_shape_clears_icon(admin_client: AsyncClient) -> None:
    shape = await create_shape(admin_client, icon_url="https://cdn.example.com/heart.svg")

    response = await admin_client.patch(f"{SHAPES_URL}/{shape['id']}", json={"icon_url": None})

    assert response.status_code == 200
    assert response.json()["icon_url"] is None


async def test_delete_shape(admin_client: AsyncClient) -> None:
    shape = await create_shape(admin_client)

    delete_response = await admin_client.delete(f"{SHAPES_URL}/{shape['id']}")
    list_response = await admin_client.get(SHAPES_URL)

    assert delete_response.status_code == 204
    assert list_response.json() == []


async def test_create_shape_rejects_invalid_icon_url(admin_client: AsyncClient) -> None:
    response = await admin_client.post(SHAPES_URL, json={"name": "Heart", "icon_url": "not-a-url"})

    assert response.status_code == 422


async def test_create_shape_rejects_too_long_icon_url(admin_client: AsyncClient) -> None:
    long_icon_url = "https://cdn.example.com/" + "a" * 500
    response = await admin_client.post(
        SHAPES_URL, json={"name": "Heart", "icon_url": long_icon_url}
    )

    assert response.status_code == 422


async def test_update_shape_sets_icon(admin_client: AsyncClient) -> None:
    shape = await create_shape(admin_client)

    response = await admin_client.patch(
        f"{SHAPES_URL}/{shape['id']}",
        json={"icon_url": "https://cdn.example.com/oval.svg"},
    )

    assert response.status_code == 200
    assert response.json()["icon_url"] == "https://cdn.example.com/oval.svg"
