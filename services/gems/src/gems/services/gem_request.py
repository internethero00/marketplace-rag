import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gems.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableEntityError,
)
from gems.db.transactions import commit_or_raise_conflict
from gems.models import GemRequest, RequestStatus
from gems.repositories.gem_request import GemRequestRepository
from gems.repositories.gem_type import GemTypeRepository
from gems.repositories.shape import ShapeRepository
from gems.schemas.gem_request import GemRequestCreate, GemRequestFeedQuery, GemRequestUpdate

RANGE_NAMES = ("weight", "length", "width", "depth", "price")
REFERENCE_FIELDS = ("gem_type_id", "shape_id", "color_id", "treatment_id")
STALE_REFERENCE_MESSAGE = "Referenced dictionary entry no longer exists"


class GemRequestService:
    def __init__(
        self,
        session: AsyncSession,
        repository: GemRequestRepository,
        gem_type_repository: GemTypeRepository,
        shape_repository: ShapeRepository,
    ) -> None:
        self.session = session
        self.repository = repository
        self.gem_type_repository = gem_type_repository
        self.shape_repository = shape_repository

    async def get_request(self, request_id: uuid.UUID) -> GemRequest:
        gem_request = await self.repository.get(request_id)
        if gem_request is None:
            raise NotFoundError("Gem request not found")
        return gem_request

    async def get_visible_request(self, request_id: uuid.UUID, viewer_id: uuid.UUID) -> GemRequest:
        gem_request = await self.get_request(request_id)
        is_owner = gem_request.buyer_id == viewer_id
        if not is_owner and gem_request.status != RequestStatus.ACTIVE:
            raise NotFoundError("Gem request not found")
        return gem_request

    async def get_own_request(self, request_id: uuid.UUID, buyer_id: uuid.UUID) -> GemRequest:
        gem_request = await self.get_request(request_id)
        self.ensure_owner(gem_request, buyer_id)
        return gem_request

    async def get_own_request_for_update(
        self,
        request_id: uuid.UUID,
        buyer_id: uuid.UUID,
    ) -> GemRequest:
        gem_request = await self.repository.get_for_update(request_id)
        if gem_request is None:
            raise NotFoundError("Gem request not found")
        self.ensure_owner(gem_request, buyer_id)
        return gem_request

    async def list_my_requests(
        self,
        buyer_id: uuid.UUID,
        status: RequestStatus | None,
        limit: int,
        offset: int,
    ) -> tuple[Sequence[GemRequest], int]:
        requests = await self.repository.list_by_buyer(buyer_id, status, limit, offset)
        total = await self.repository.count_by_buyer(buyer_id, status)
        return requests, total

    async def list_feed(
        self,
        viewer_id: uuid.UUID,
        feed_query: GemRequestFeedQuery,
    ) -> tuple[Sequence[GemRequest], int]:
        requests = await self.repository.list_feed(viewer_id, feed_query)
        total = await self.repository.count_feed(viewer_id, feed_query)
        return requests, total

    async def create_request(self, buyer_id: uuid.UUID, data: GemRequestCreate) -> GemRequest:
        await self.validate_references(
            gem_type_id=data.gem_type_id,
            shape_id=data.shape_id,
            color_id=data.color_id,
            treatment_id=data.treatment_id,
        )

        request_fields = data.model_dump(exclude={"duration_days"})
        expires_at = datetime.now(UTC) + timedelta(days=data.duration_days)
        gem_request = GemRequest(**request_fields, buyer_id=buyer_id, expires_at=expires_at)
        self.repository.add(gem_request)

        await commit_or_raise_conflict(
            self.session, foreign_key_violation_message=STALE_REFERENCE_MESSAGE
        )
        await self.session.refresh(gem_request)
        return gem_request

    async def update_request(
        self,
        request_id: uuid.UUID,
        buyer_id: uuid.UUID,
        data: GemRequestUpdate,
    ) -> GemRequest:
        gem_request = await self.get_own_request_for_update(request_id, buyer_id)
        self.ensure_request_is_open(gem_request)

        changes = data.model_dump(exclude_unset=True)
        self.validate_ranges_after_changes(gem_request, changes)

        reference_changed = any(field in changes for field in REFERENCE_FIELDS)
        if reference_changed:
            await self.validate_references(
                gem_type_id=changes.get("gem_type_id", gem_request.gem_type_id),
                shape_id=changes.get("shape_id", gem_request.shape_id),
                color_id=changes.get("color_id", gem_request.color_id),
                treatment_id=changes.get("treatment_id", gem_request.treatment_id),
            )

        for field_name, new_value in changes.items():
            setattr(gem_request, field_name, new_value)

        await commit_or_raise_conflict(
            self.session, foreign_key_violation_message=STALE_REFERENCE_MESSAGE
        )
        await self.session.refresh(gem_request)
        return gem_request

    async def close_request(self, request_id: uuid.UUID, buyer_id: uuid.UUID) -> GemRequest:
        gem_request = await self.get_own_request_for_update(request_id, buyer_id)
        self.ensure_request_is_open(gem_request)

        gem_request.status = RequestStatus.CLOSED

        await self.session.commit()
        await self.session.refresh(gem_request)
        return gem_request

    def ensure_owner(self, gem_request: GemRequest, buyer_id: uuid.UUID) -> None:
        if gem_request.buyer_id != buyer_id:
            raise ForbiddenError("Gem request belongs to another user")

    def ensure_request_is_open(self, gem_request: GemRequest) -> None:
        if gem_request.status != RequestStatus.ACTIVE:
            raise ConflictError(f"Gem request is {gem_request.status}")
        if gem_request.expires_at <= datetime.now(UTC):
            raise ConflictError("Gem request has expired")

    def validate_ranges_after_changes(
        self,
        gem_request: GemRequest,
        changes: dict[str, Any],
    ) -> None:
        for range_name in RANGE_NAMES:
            lower_field = f"{range_name}_from"
            upper_field = f"{range_name}_to"

            lower: Decimal | None = changes.get(lower_field, getattr(gem_request, lower_field))
            upper: Decimal | None = changes.get(upper_field, getattr(gem_request, upper_field))

            if lower is not None and upper is not None and lower > upper:
                raise UnprocessableEntityError(
                    f"{lower_field} must be less than or equal to {upper_field}"
                )

    async def validate_references(
        self,
        gem_type_id: uuid.UUID,
        shape_id: uuid.UUID | None,
        color_id: uuid.UUID | None,
        treatment_id: uuid.UUID | None,
    ) -> None:
        gem_type = await self.gem_type_repository.get(gem_type_id)
        if gem_type is None or not gem_type.is_active:
            raise UnprocessableEntityError("Gem type not found or inactive")

        if shape_id is not None:
            shape = await self.shape_repository.get(shape_id)
            if shape is None or not shape.is_active:
                raise UnprocessableEntityError("Shape not found or inactive")

        if color_id is not None:
            color = await self.gem_type_repository.get_color(gem_type_id, color_id)
            if color is None:
                raise UnprocessableEntityError("Color does not belong to the gem type")

        if treatment_id is not None:
            treatment = await self.gem_type_repository.get_treatment(gem_type_id, treatment_id)
            if treatment is None:
                raise UnprocessableEntityError("Treatment does not belong to the gem type")
