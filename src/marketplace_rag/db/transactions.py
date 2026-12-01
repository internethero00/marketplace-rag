from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from marketplace_rag.core.exceptions import ConflictError

UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"


def get_sqlstate(error: IntegrityError) -> str | None:
    sqlstate: str | None = getattr(error.orig, "sqlstate", None)
    return sqlstate


async def commit_or_raise_conflict(
    session: AsyncSession,
    *,
    unique_violation_message: str | None = None,
    foreign_key_violation_message: str | None = None,
) -> None:
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()

        sqlstate = get_sqlstate(error)
        if sqlstate == UNIQUE_VIOLATION and unique_violation_message is not None:
            raise ConflictError(unique_violation_message) from error
        if sqlstate == FOREIGN_KEY_VIOLATION and foreign_key_violation_message is not None:
            raise ConflictError(foreign_key_violation_message) from error

        raise
