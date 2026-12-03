from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from marketplace_rag.core.exceptions import ConflictError
from marketplace_rag.db.transactions import commit_or_raise_conflict
from marketplace_rag.models import GemType


async def test_unique_violation_becomes_conflict(db_session: AsyncSession) -> None:
    db_session.add(GemType(name="Ruby"))
    await db_session.commit()

    db_session.add(GemType(name="Ruby"))
    with pytest.raises(ConflictError, match="already exists"):
        await commit_or_raise_conflict(db_session, unique_violation_message="already exists")


async def test_unexpected_integrity_error_is_not_converted(db_session: AsyncSession) -> None:
    db_session.add(GemType(name="Ruby", mohs_hardness=Decimal("11")))

    with pytest.raises(IntegrityError):
        await commit_or_raise_conflict(db_session, unique_violation_message="already exists")
