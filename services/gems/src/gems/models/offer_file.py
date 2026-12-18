import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from gems.db.base import Base, UUIDPrimaryKeyMixin
from gems.models.gem_request import enum_values
from gems.models.offer import Offer


class OfferFileKind(enum.StrEnum):
    PHOTO = "photo"
    CERTIFICATE = "certificate"


class OfferFile(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "offer_files"

    offer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("offers.id", ondelete="CASCADE"),
        index=True,
    )
    kind: Mapped[OfferFileKind] = mapped_column(
        Enum(OfferFileKind, name="offer_file_kind", values_callable=enum_values),
        default=OfferFileKind.PHOTO,
    )
    storage_key: Mapped[str] = mapped_column(String(500), unique=True)
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(
        CheckConstraint("size_bytes > 0", name="size_bytes_positive"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    offer: Mapped[Offer] = relationship(back_populates="files")
