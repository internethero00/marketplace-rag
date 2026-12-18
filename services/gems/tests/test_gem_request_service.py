import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from gems.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableEntityError,
)
from gems.models import GemColor, GemRequest, GemTreatment, GemType, RequestStatus, Shape
from gems.repositories.gem_request import GemRequestRepository
from gems.repositories.gem_type import GemTypeRepository
from gems.repositories.shape import ShapeRepository
from gems.schemas.gem_request import GemRequestCreate, GemRequestUpdate
from gems.services.gem_request import GemRequestService

BUYER_ID = uuid.uuid4()
STRANGER_ID = uuid.uuid4()


@pytest.fixture
def service(db_session: AsyncSession) -> GemRequestService:
    return GemRequestService(
        db_session,
        GemRequestRepository(db_session),
        GemTypeRepository(db_session),
        ShapeRepository(db_session),
    )


@pytest.fixture
async def ruby(db_session: AsyncSession) -> GemType:
    gem_type = GemType(
        name="Ruby",
        colors=[GemColor(name="Red")],
        treatments=[GemTreatment(name="Heated")],
    )
    db_session.add(gem_type)
    await db_session.flush()
    return gem_type


@pytest.fixture
async def sapphire(db_session: AsyncSession) -> GemType:
    gem_type = GemType(name="Sapphire", colors=[GemColor(name="Blue")])
    db_session.add(gem_type)
    await db_session.flush()
    return gem_type


@pytest.fixture
async def oval(db_session: AsyncSession) -> Shape:
    shape = Shape(name="Oval")
    db_session.add(shape)
    await db_session.flush()
    return shape


def create_data(gem_type: GemType, **fields: Any) -> GemRequestCreate:
    return GemRequestCreate.model_validate({"gem_type_id": gem_type.id, **fields})


async def create_request(
    service: GemRequestService,
    gem_type: GemType,
    **fields: Any,
) -> GemRequest:
    return await service.create_request(BUYER_ID, create_data(gem_type, **fields))


async def test_create_request_fills_owner_expiration_and_references(
    service: GemRequestService,
    ruby: GemType,
    oval: Shape,
) -> None:
    before_creation = datetime.now(UTC)

    gem_request = await create_request(
        service,
        ruby,
        shape_id=oval.id,
        color_id=ruby.colors[0].id,
        treatment_id=ruby.treatments[0].id,
        duration_days=10,
    )

    assert gem_request.buyer_id == BUYER_ID
    assert gem_request.status == RequestStatus.ACTIVE
    assert gem_request.gem_type.name == "Ruby"
    assert gem_request.shape is not None
    assert gem_request.color is not None
    assert gem_request.color.name == "Red"
    expected_expiration = before_creation + timedelta(days=10)
    assert abs(gem_request.expires_at - expected_expiration) < timedelta(seconds=5)


async def test_create_request_rejects_unknown_gem_type(service: GemRequestService) -> None:
    data = GemRequestCreate.model_validate({"gem_type_id": uuid.uuid4()})

    with pytest.raises(UnprocessableEntityError, match="Gem type not found"):
        await service.create_request(BUYER_ID, data)


async def test_create_request_rejects_inactive_gem_type(
    db_session: AsyncSession,
    service: GemRequestService,
    ruby: GemType,
) -> None:
    ruby.is_active = False
    await db_session.flush()

    with pytest.raises(UnprocessableEntityError, match="inactive"):
        await create_request(service, ruby)


async def test_create_request_rejects_inactive_shape(
    db_session: AsyncSession,
    service: GemRequestService,
    ruby: GemType,
    oval: Shape,
) -> None:
    oval.is_active = False
    await db_session.flush()

    with pytest.raises(UnprocessableEntityError, match="Shape not found or inactive"):
        await create_request(service, ruby, shape_id=oval.id)


async def test_create_request_rejects_color_of_another_gem_type(
    service: GemRequestService,
    ruby: GemType,
    sapphire: GemType,
) -> None:
    with pytest.raises(UnprocessableEntityError, match="Color does not belong"):
        await create_request(service, ruby, color_id=sapphire.colors[0].id)


async def test_get_own_request_forbids_another_user(
    service: GemRequestService,
    ruby: GemType,
) -> None:
    gem_request = await create_request(service, ruby)

    with pytest.raises(ForbiddenError):
        await service.get_own_request(gem_request.id, STRANGER_ID)


async def test_get_request_raises_not_found(service: GemRequestService) -> None:
    with pytest.raises(NotFoundError):
        await service.get_request(uuid.uuid4())


async def test_list_my_requests_returns_page_and_total(
    service: GemRequestService,
    ruby: GemType,
) -> None:
    for _ in range(3):
        await create_request(service, ruby)

    requests, total = await service.list_my_requests(BUYER_ID, status=None, limit=2, offset=0)

    assert len(requests) == 2
    assert total == 3


async def test_update_request_changes_only_sent_fields(
    service: GemRequestService,
    ruby: GemType,
    oval: Shape,
) -> None:
    gem_request = await create_request(service, ruby, shape_id=oval.id, city="Moscow")

    updated = await service.update_request(
        gem_request.id,
        BUYER_ID,
        GemRequestUpdate.model_validate({"city": "Dubai", "shape_id": None}),
    )

    assert updated.city == "Dubai"
    assert updated.shape_id is None
    assert updated.gem_type_id == ruby.id


async def test_update_request_checks_range_against_stored_value(
    service: GemRequestService,
    ruby: GemType,
) -> None:
    gem_request = await create_request(service, ruby, weight_to="2")

    with pytest.raises(UnprocessableEntityError, match="weight_from must be less than"):
        await service.update_request(
            gem_request.id,
            BUYER_ID,
            GemRequestUpdate.model_validate({"weight_from": "5"}),
        )


async def test_update_request_rechecks_color_when_gem_type_changes(
    service: GemRequestService,
    ruby: GemType,
    sapphire: GemType,
) -> None:
    gem_request = await create_request(service, ruby, color_id=ruby.colors[0].id)

    with pytest.raises(UnprocessableEntityError, match="Color does not belong"):
        await service.update_request(
            gem_request.id,
            BUYER_ID,
            GemRequestUpdate.model_validate({"gem_type_id": sapphire.id}),
        )


async def test_update_request_of_another_user_is_forbidden(
    service: GemRequestService,
    ruby: GemType,
) -> None:
    gem_request = await create_request(service, ruby)

    with pytest.raises(ForbiddenError):
        await service.update_request(
            gem_request.id,
            STRANGER_ID,
            GemRequestUpdate.model_validate({"city": "Dubai"}),
        )


async def test_close_request_sets_closed_status(
    service: GemRequestService,
    ruby: GemType,
) -> None:
    gem_request = await create_request(service, ruby)

    closed = await service.close_request(gem_request.id, BUYER_ID)

    assert closed.status == RequestStatus.CLOSED


async def test_closed_request_cannot_be_closed_or_edited_again(
    service: GemRequestService,
    ruby: GemType,
) -> None:
    gem_request = await create_request(service, ruby)
    await service.close_request(gem_request.id, BUYER_ID)

    with pytest.raises(ConflictError, match="closed"):
        await service.close_request(gem_request.id, BUYER_ID)
    with pytest.raises(ConflictError, match="closed"):
        await service.update_request(
            gem_request.id,
            BUYER_ID,
            GemRequestUpdate.model_validate({"city": "Dubai"}),
        )


async def test_request_past_expiration_cannot_be_edited(
    db_session: AsyncSession,
    service: GemRequestService,
    ruby: GemType,
) -> None:
    gem_request = await create_request(service, ruby)
    gem_request.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.flush()

    with pytest.raises(ConflictError, match="expired"):
        await service.update_request(
            gem_request.id,
            BUYER_ID,
            GemRequestUpdate.model_validate({"weight_from": Decimal("1")}),
        )
