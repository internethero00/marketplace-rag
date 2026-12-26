import enum
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    and_,
    false,
    func,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from gems.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from gems.models.gem_type import GemColor, GemTreatment, GemType
from gems.models.shape import Shape


class QuantityType(enum.StrEnum):
    SINGLE = "single"
    PAIR = "pair"
    LAYOUT = "layout"
    PARCEL = "parcel"


class PriceType(enum.StrEnum):
    PER_CARAT = "per_carat"
    TOTAL = "total"


class RequestStatus(enum.StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"
    EXPIRED = "expired"
    BLOCKED = "blocked"


def enum_values(enum_class: type[enum.StrEnum]) -> list[str]:
    return [member.value for member in enum_class]


class GemRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "gem_requests"
    __table_args__ = (
        CheckConstraint("weight_from <= weight_to", name="weight_range"),
        CheckConstraint("length_from <= length_to", name="length_range"),
        CheckConstraint("width_from <= width_to", name="width_range"),
        CheckConstraint("depth_from <= depth_to", name="depth_range"),
        CheckConstraint("price_from <= price_to", name="price_range"),
        ForeignKeyConstraint(
            ["color_id", "gem_type_id"],
            ["gem_colors.id", "gem_colors.gem_type_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["treatment_id", "gem_type_id"],
            ["gem_treatments.id", "gem_treatments.gem_type_id"],
            ondelete="RESTRICT",
        ),
        Index("ix_gem_requests_feed", "status", "gem_type_id", "expires_at"),
    )

    buyer_id: Mapped[uuid.UUID] = mapped_column(index=True)

    gem_type_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("gem_types.id", ondelete="RESTRICT"),
    )
    shape_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("shapes.id", ondelete="RESTRICT"),
    )
    color_id: Mapped[uuid.UUID | None] = mapped_column()
    treatment_id: Mapped[uuid.UUID | None] = mapped_column()

    origin: Mapped[str | None] = mapped_column(String(100))
    quantity_type: Mapped[QuantityType] = mapped_column(
        Enum(QuantityType, name="quantity_type", values_callable=enum_values),
        default=QuantityType.SINGLE,
    )

    weight_from: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("weight_from > 0", name="weight_from_positive"),
    )
    weight_to: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("weight_to > 0", name="weight_to_positive"),
    )
    length_from: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("length_from > 0", name="length_from_positive"),
    )
    length_to: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("length_to > 0", name="length_to_positive"),
    )
    width_from: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("width_from > 0", name="width_from_positive"),
    )
    width_to: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("width_to > 0", name="width_to_positive"),
    )
    depth_from: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("depth_from > 0", name="depth_from_positive"),
    )
    depth_to: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("depth_to > 0", name="depth_to_positive"),
    )

    clarity: Mapped[str | None] = mapped_column(String(50))
    certificate_required: Mapped[bool] = mapped_column(default=False, server_default=false())

    price_type: Mapped[PriceType] = mapped_column(
        Enum(PriceType, name="price_type", values_callable=enum_values),
        default=PriceType.TOTAL,
    )
    price_from: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        CheckConstraint("price_from >= 0", name="price_from_not_negative"),
    )
    price_to: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        CheckConstraint("price_to >= 0", name="price_to_not_negative"),
    )

    city: Mapped[str | None] = mapped_column(String(100))
    hide_profile: Mapped[bool] = mapped_column(default=False, server_default=false())

    status: Mapped[RequestStatus] = mapped_column(
        Enum(RequestStatus, name="gem_request_status", values_callable=enum_values),
        default=RequestStatus.ACTIVE,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    gem_type: Mapped[GemType] = relationship(lazy="selectin")
    shape: Mapped[Shape | None] = relationship(lazy="selectin")
    color: Mapped[GemColor | None] = relationship(lazy="selectin", viewonly=True)
    treatment: Mapped[GemTreatment | None] = relationship(lazy="selectin", viewonly=True)

    @hybrid_property
    def is_open(self) -> bool:
        return self.status == RequestStatus.ACTIVE and self.expires_at > datetime.now(UTC)

    @is_open.inplace.expression
    @classmethod
    def _is_open_expression(cls) -> ColumnElement[bool]:
        return and_(cls.status == RequestStatus.ACTIVE, cls.expires_at > func.now())
