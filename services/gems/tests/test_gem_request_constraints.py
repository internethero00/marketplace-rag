import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gems.models import GemColor, GemRequest, GemTreatment, GemType


async def create_ruby_and_sapphire(db_session: AsyncSession) -> tuple[GemType, GemType]:
    ruby = GemType(
        name="Ruby",
        colors=[GemColor(name="Red")],
        treatments=[GemTreatment(name="Heated")],
    )
    sapphire = GemType(
        name="Sapphire",
        colors=[GemColor(name="Blue")],
        treatments=[GemTreatment(name="Diffused")],
    )
    db_session.add_all([ruby, sapphire])
    await db_session.flush()
    return ruby, sapphire


def make_request(gem_type: GemType, **fields: object) -> GemRequest:
    return GemRequest(
        buyer_id=uuid.uuid4(),
        gem_type_id=gem_type.id,
        expires_at=datetime.now(UTC) + timedelta(days=7),
        **fields,
    )


async def test_request_accepts_color_and_treatment_of_its_gem_type(
    db_session: AsyncSession,
) -> None:
    ruby, _sapphire = await create_ruby_and_sapphire(db_session)

    db_session.add(
        make_request(
            ruby,
            color_id=ruby.colors[0].id,
            treatment_id=ruby.treatments[0].id,
        )
    )

    await db_session.flush()


async def test_request_accepts_empty_color_and_treatment(db_session: AsyncSession) -> None:
    ruby, _sapphire = await create_ruby_and_sapphire(db_session)

    db_session.add(make_request(ruby))

    await db_session.flush()


async def test_request_rejects_color_of_another_gem_type(db_session: AsyncSession) -> None:
    ruby, sapphire = await create_ruby_and_sapphire(db_session)

    db_session.add(make_request(ruby, color_id=sapphire.colors[0].id))

    with pytest.raises(IntegrityError, match="fk_gem_requests_color_id_gem_colors"):
        await db_session.flush()


async def test_request_rejects_treatment_of_another_gem_type(db_session: AsyncSession) -> None:
    ruby, sapphire = await create_ruby_and_sapphire(db_session)

    db_session.add(make_request(ruby, treatment_id=sapphire.treatments[0].id))

    with pytest.raises(IntegrityError, match="fk_gem_requests_treatment_id_gem_treatments"):
        await db_session.flush()
