from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

Measurement = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]


class InputSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ReadSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def ensure_not_null[T](value: T | None) -> T:
    if value is None:
        raise ValueError("field cannot be null")
    return value


def ensure_bounds_order(
    lower: Decimal | None,
    upper: Decimal | None,
    lower_name: str,
    upper_name: str,
) -> None:
    if lower is None or upper is None:
        return
    if lower > upper:
        raise ValueError(f"{lower_name} must be less than or equal to {upper_name}")


def ensure_range_order(lower: Decimal | None, upper: Decimal | None, field_name: str) -> None:
    ensure_bounds_order(lower, upper, f"{field_name}_from", f"{field_name}_to")


def remove_duplicate_names(names: list[str]) -> list[str]:
    seen_names: set[str] = set()
    unique_names: list[str] = []

    for name in names:
        normalized_name = name.casefold()
        if normalized_name in seen_names:
            continue
        seen_names.add(normalized_name)
        unique_names.append(name)

    return unique_names


class Page[ItemT](BaseModel):
    items: list[ItemT]
    total: int
    limit: int
    offset: int
