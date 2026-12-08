import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from gems.models.gem_request import PriceType
from gems.models.offer import OfferStatus
from gems.models.offer_file import OfferFileKind
from gems.schemas.common import InputSchema, Measurement, ReadSchema

OfferPrice = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
CertificateField = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Comment = Annotated[str, StringConstraints(min_length=1, max_length=500)]


class OfferCreate(InputSchema):
    weight: Measurement
    length: Measurement | None = None
    width: Measurement | None = None
    depth: Measurement | None = None
    price_type: PriceType = PriceType.TOTAL
    price: OfferPrice
    certificate_lab: CertificateField | None = None
    certificate_number: CertificateField | None = None
    comment: Comment | None = None

    @model_validator(mode="after")
    def check_certificate_number_has_lab(self) -> Self:
        if self.certificate_number is not None and self.certificate_lab is None:
            raise ValueError("certificate_lab is required when certificate_number is given")
        return self


class OfferFileRead(ReadSchema):
    id: uuid.UUID
    kind: OfferFileKind
    content_type: str
    size_bytes: int
    created_at: datetime


class OfferRead(ReadSchema):
    id: uuid.UUID
    request_id: uuid.UUID
    seller_id: uuid.UUID
    weight: Decimal
    length: Decimal | None
    width: Decimal | None
    depth: Decimal | None
    price_type: PriceType
    price: Decimal
    certificate_lab: str | None
    certificate_number: str | None
    comment: str | None
    status: OfferStatus
    files: list[OfferFileRead]
    created_at: datetime
    updated_at: datetime
