import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import Field, StringConstraints, field_validator, model_validator

from gems.models.gem_request import PriceType, QuantityType, RequestStatus
from gems.schemas.common import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    InputSchema,
    Measurement,
    ReadSchema,
    ensure_bounds_order,
    ensure_not_null,
    ensure_range_order,
)
from gems.schemas.gem_type import GemAttributeRead, GemTypeShort
from gems.schemas.shape import ShapeShort

DEFAULT_DURATION_DAYS = 30
MAX_DURATION_DAYS = 90

PriceBound = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Origin = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Clarity = Annotated[str, StringConstraints(min_length=1, max_length=50)]
City = Annotated[str, StringConstraints(min_length=1, max_length=100)]
DurationDays = Annotated[int, Field(ge=1, le=MAX_DURATION_DAYS)]


class GemRequestRanges(InputSchema):
    weight_from: Measurement | None = None
    weight_to: Measurement | None = None
    length_from: Measurement | None = None
    length_to: Measurement | None = None
    width_from: Measurement | None = None
    width_to: Measurement | None = None
    depth_from: Measurement | None = None
    depth_to: Measurement | None = None
    price_from: PriceBound | None = None
    price_to: PriceBound | None = None

    @model_validator(mode="after")
    def check_ranges(self) -> Self:
        ensure_range_order(self.weight_from, self.weight_to, "weight")
        ensure_range_order(self.length_from, self.length_to, "length")
        ensure_range_order(self.width_from, self.width_to, "width")
        ensure_range_order(self.depth_from, self.depth_to, "depth")
        ensure_range_order(self.price_from, self.price_to, "price")
        return self


class GemRequestCreate(GemRequestRanges):
    gem_type_id: uuid.UUID
    shape_id: uuid.UUID | None = None
    color_id: uuid.UUID | None = None
    treatment_id: uuid.UUID | None = None
    origin: Origin | None = None
    quantity_type: QuantityType = QuantityType.SINGLE
    clarity: Clarity | None = None
    certificate_required: bool = False
    price_type: PriceType = PriceType.TOTAL
    city: City | None = None
    hide_profile: bool = False
    duration_days: DurationDays = DEFAULT_DURATION_DAYS


class GemRequestUpdate(GemRequestRanges):
    gem_type_id: uuid.UUID | None = None
    shape_id: uuid.UUID | None = None
    color_id: uuid.UUID | None = None
    treatment_id: uuid.UUID | None = None
    origin: Origin | None = None
    quantity_type: QuantityType | None = None
    clarity: Clarity | None = None
    certificate_required: bool | None = None
    price_type: PriceType | None = None
    city: City | None = None
    hide_profile: bool | None = None

    @field_validator(
        "gem_type_id",
        "quantity_type",
        "certificate_required",
        "price_type",
        "hide_profile",
    )
    @classmethod
    def forbid_null(cls, value: object) -> object:
        return ensure_not_null(value)


class GemRequestRead(ReadSchema):
    id: uuid.UUID
    buyer_id: uuid.UUID | None
    gem_type: GemTypeShort
    shape: ShapeShort | None
    color: GemAttributeRead | None
    treatment: GemAttributeRead | None
    origin: str | None
    quantity_type: QuantityType
    weight_from: Decimal | None
    weight_to: Decimal | None
    length_from: Decimal | None
    length_to: Decimal | None
    width_from: Decimal | None
    width_to: Decimal | None
    depth_from: Decimal | None
    depth_to: Decimal | None
    clarity: str | None
    certificate_required: bool
    price_type: PriceType
    price_from: Decimal | None
    price_to: Decimal | None
    city: str | None
    hide_profile: bool
    status: RequestStatus
    expires_at: datetime
    created_at: datetime
    updated_at: datetime


class FeedSort(enum.StrEnum):
    NEWEST = "newest"
    EXPIRING_SOON = "expiring_soon"
    BUDGET_DESC = "budget_desc"


class GemRequestFeedQuery(InputSchema):
    gem_type_id: uuid.UUID | None = None
    shape_id: uuid.UUID | None = None
    color_id: uuid.UUID | None = None
    treatment_id: uuid.UUID | None = None
    quantity_type: QuantityType | None = None
    certificate_required: bool | None = None
    city: City | None = None
    weight_min: Measurement | None = None
    weight_max: Measurement | None = None
    price_type: PriceType | None = None
    price_min: PriceBound | None = None
    price_max: PriceBound | None = None
    sort: FeedSort = FeedSort.NEWEST
    limit: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)
    offset: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def check_filters(self) -> Self:
        ensure_bounds_order(self.weight_min, self.weight_max, "weight_min", "weight_max")
        ensure_bounds_order(self.price_min, self.price_max, "price_min", "price_max")

        price_filter_given = self.price_min is not None or self.price_max is not None
        if price_filter_given and self.price_type is None:
            raise ValueError("price_type is required when filtering by price")

        sorting_by_budget = self.sort == FeedSort.BUDGET_DESC
        if sorting_by_budget and self.price_type is None:
            raise ValueError("price_type is required when sorting by budget")

        return self
