import uuid
from typing import Any

from httpx import AsyncClient

GEM_TYPES_URL = "/api/v1/gem-types"


async def create_gem_type(client: AsyncClient, **fields: Any) -> dict[str, Any]:
    payload = {"name": "Ruby", **fields}
    response = await client.post(GEM_TYPES_URL, json=payload)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def test_create_gem_type_with_colors_and_treatments(client: AsyncClient) -> None:
    gem_type = await create_gem_type(
        client,
        mohs_hardness="9",
        colors=["Red", "Pink"],
        treatments=["Heated"],
    )

    assert gem_type["name"] == "Ruby"
    assert gem_type["mohs_hardness"] == "9.0"
    assert gem_type["is_active"] is True
    assert [color["name"] for color in gem_type["colors"]] == ["Pink", "Red"]
    assert [treatment["name"] for treatment in gem_type["treatments"]] == ["Heated"]


async def test_create_duplicate_gem_type_returns_conflict(client: AsyncClient) -> None:
    await create_gem_type(client)

    response = await client.post(GEM_TYPES_URL, json={"name": "Ruby"})

    assert response.status_code == 409


async def test_list_hides_inactive_gem_types_by_default(client: AsyncClient) -> None:
    await create_gem_type(client, name="Ruby")
    await create_gem_type(client, name="Opal", is_active=False)

    default_response = await client.get(GEM_TYPES_URL)
    full_response = await client.get(GEM_TYPES_URL, params={"include_inactive": True})

    assert [item["name"] for item in default_response.json()] == ["Ruby"]
    assert [item["name"] for item in full_response.json()] == ["Opal", "Ruby"]


async def test_get_unknown_gem_type_returns_not_found(client: AsyncClient) -> None:
    response = await client.get(f"{GEM_TYPES_URL}/{uuid.uuid4()}")

    assert response.status_code == 404


async def test_update_gem_type(client: AsyncClient) -> None:
    gem_type = await create_gem_type(client)

    response = await client.patch(
        f"{GEM_TYPES_URL}/{gem_type['id']}",
        json={"mohs_hardness": "8.5"},
    )

    assert response.status_code == 200
    assert response.json()["mohs_hardness"] == "8.5"
    assert response.json()["name"] == "Ruby"


async def test_update_gem_type_rejects_null_name(client: AsyncClient) -> None:
    gem_type = await create_gem_type(client)

    response = await client.patch(f"{GEM_TYPES_URL}/{gem_type['id']}", json={"name": None})

    assert response.status_code == 422


async def test_delete_gem_type(client: AsyncClient) -> None:
    gem_type = await create_gem_type(client)

    delete_response = await client.delete(f"{GEM_TYPES_URL}/{gem_type['id']}")
    get_response = await client.get(f"{GEM_TYPES_URL}/{gem_type['id']}")

    assert delete_response.status_code == 204
    assert get_response.status_code == 404


async def test_add_and_delete_color(client: AsyncClient) -> None:
    gem_type = await create_gem_type(client)
    colors_url = f"{GEM_TYPES_URL}/{gem_type['id']}/colors"

    add_response = await client.post(colors_url, json={"name": "Red"})
    duplicate_response = await client.post(colors_url, json={"name": "Red"})
    color_id = add_response.json()["id"]
    delete_response = await client.delete(f"{colors_url}/{color_id}")
    gem_type_response = await client.get(f"{GEM_TYPES_URL}/{gem_type['id']}")

    assert add_response.status_code == 201
    assert duplicate_response.status_code == 409
    assert delete_response.status_code == 204
    assert gem_type_response.json()["colors"] == []


async def test_add_treatment_to_unknown_gem_type_returns_not_found(client: AsyncClient) -> None:
    response = await client.post(
        f"{GEM_TYPES_URL}/{uuid.uuid4()}/treatments",
        json={"name": "Heated"},
    )

    assert response.status_code == 404
