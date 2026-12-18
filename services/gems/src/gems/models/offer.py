import enum
import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from gems.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from gems.models.gem_request import GemRequest, PriceType, enum_values

if TYPE_CHECKING:
    from gems.models.offer_file import OfferFile


class OfferStatus(enum.StrEnum):
    SENT = "sent"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class Offer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "offers"
    __table_args__ = (UniqueConstraint("request_id", "seller_id"),)

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("gem_requests.id", ondelete="RESTRICT"),
    )
    seller_id: Mapped[uuid.UUID] = mapped_column(index=True)

    weight: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("weight > 0", name="weight_positive"),
    )
    length: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("length > 0", name="length_positive"),
    )
    width: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("width > 0", name="width_positive"),
    )
    depth: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        CheckConstraint("depth > 0", name="depth_positive"),
    )

    price_type: Mapped[PriceType] = mapped_column(
        Enum(PriceType, name="price_type", values_callable=enum_values),
        default=PriceType.TOTAL,
    )
    price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        CheckConstraint("price > 0", name="price_positive"),
    )

    certificate_lab: Mapped[str | None] = mapped_column(String(100))
    certificate_number: Mapped[str | None] = mapped_column(String(100))
    comment: Mapped[str | None] = mapped_column(String(500))

    status: Mapped[OfferStatus] = mapped_column(
        Enum(OfferStatus, name="offer_status", values_callable=enum_values),
        default=OfferStatus.SENT,
    )

    request: Mapped[GemRequest] = relationship()
    files: Mapped[list["OfferFile"]] = relationship(
        back_populates="offer",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
