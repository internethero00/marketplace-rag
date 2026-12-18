import uuid
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from gems.models.gem_request import PriceType, QuantityType
from gems.schemas.gem_request import DEFAULT_DURATION_DAYS, GemRequestCreate, GemRequestUpdate
from gems.schemas.offer import OfferCreate

GEM_TYPE_ID = str(uuid.uuid4())


def test_request_create_applies_defaults() -> None:
    request = GemRequestCreate.model_validate({"gem_type_id": GEM_TYPE_ID})

    assert request.quantity_type == QuantityType.SINGLE
    assert request.price_type == PriceType.TOTAL
    assert request.certificate_required is False
    assert request.hide_profile is False
    assert request.duration_days == DEFAULT_DURATION_DAYS


@pytest.mark.parametrize("range_name", ["weight", "length", "width", "depth", "price"])
def test_request_range_lower_bound_cannot_exceed_upper(range_name: str) -> None:
    data = {"gem_type_id": GEM_TYPE_ID, f"{range_name}_from": "5", f"{range_name}_to": "2"}

    with pytest.raises(ValidationError, match=f"{range_name}_from must be less than or equal"):
        GemRequestCreate.model_validate(data)


def test_request_range_with_single_bound_is_valid() -> None:
    request = GemRequestCreate.model_validate({"gem_type_id": GEM_TYPE_ID, "weight_from": "1.5"})

    assert request.weight_from == Decimal("1.5")
    assert request.weight_to is None


@pytest.mark.parametrize(
    "invalid_fields",
    [
        pytest.param({"weight_from": "0"}, id="zero weight"),
        pytest.param({"price_to": "-1"}, id="negative price"),
        pytest.param({"weight_to": "1.234"}, id="too many decimals"),
        pytest.param({"duration_days": 0}, id="zero duration"),
        pytest.param({"duration_days": 91}, id="too long duration"),
        pytest.param({"city": "   "}, id="blank city"),
        pytest.param({"status": "closed"}, id="status is not editable"),
    ],
)
def test_request_create_rejects_invalid_fields(invalid_fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        GemRequestCreate.model_validate({"gem_type_id": GEM_TYPE_ID, **invalid_fields})


def test_request_update_keeps_only_sent_fields() -> None:
    update = GemRequestUpdate.model_validate({"city": "Moscow", "shape_id": None})

    assert update.model_dump(exclude_unset=True) == {"city": "Moscow", "shape_id": None}


@pytest.mark.parametrize("field", ["gem_type_id", "quantity_type", "price_type", "hide_profile"])
def test_request_update_forbids_null_for_required_fields(field: str) -> None:
    with pytest.raises(ValidationError, match="field cannot be null"):
        GemRequestUpdate.model_validate({field: None})


def test_offer_create_requires_weight_and_price() -> None:
    with pytest.raises(ValidationError) as error:
        OfferCreate.model_validate({})

    missing_fields = {item["loc"][0] for item in error.value.errors()}
    assert missing_fields == {"weight", "price"}


def test_offer_price_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        OfferCreate.model_validate({"weight": "1", "price": "0"})


def test_offer_certificate_number_requires_lab() -> None:
    with pytest.raises(ValidationError, match="certificate_lab is required"):
        OfferCreate.model_validate({"weight": "1", "price": "100", "certificate_number": "123"})
