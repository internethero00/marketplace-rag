import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from gems.core.exceptions import ConflictError
from gems.models import GemRequest, GemType, RequestStatus
from gems.repositories.gem_request import GemRequestRepository
from gems.repositories.gem_type import GemTypeRepository
from gems.repositories.shape import ShapeRepository
from gems.schemas.gem_request import GemRequestUpdate
from gems.services.gem_request import GemRequestService

BUYER_ID = uuid.uuid4()
WAIT_FOR_LOCK_SECONDS = 0.3


@pytest.fixture
def make_session(test_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(test_engine, expire_on_commit=False)


@pytest.fixture
async def committed_request_id(
    make_session: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[uuid.UUID]:
    gem_type = GemType(name=f"Locking test {uuid.uuid4()}")
    async with make_session() as session:
        session.add(gem_type)
        await session.flush()
        gem_request = GemRequest(
            buyer_id=BUYER_ID,
            gem_type_id=gem_type.id,
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )
        session.add(gem_request)
        await session.commit()

    yield gem_request.id

    async with make_session() as session:
        await session.execute(delete(GemRequest).where(GemRequest.id == gem_request.id))
        await session.execute(delete(GemType).where(GemType.id == gem_type.id))
        await session.commit()


def build_service(session: AsyncSession) -> GemRequestService:
    return GemRequestService(
        session,
        GemRequestRepository(session),
        GemTypeRepository(session),
        ShapeRepository(session),
    )


async def test_close_waits_for_concurrent_close_and_then_sees_closed_status(
    make_session: async_sessionmaker[AsyncSession],
    committed_request_id: uuid.UUID,
) -> None:
    async with make_session() as first_session, make_session() as second_session:
        locked_request = await GemRequestRepository(first_session).get_for_update(
            committed_request_id
        )
        assert locked_request is not None

        second_close = asyncio.create_task(
            build_service(second_session).close_request(committed_request_id, BUYER_ID)
        )
        await asyncio.sleep(WAIT_FOR_LOCK_SECONDS)
        assert not second_close.done()

        locked_request.status = RequestStatus.CLOSED
        await first_session.commit()

        with pytest.raises(ConflictError, match="closed"):
            await second_close


async def test_update_waits_for_concurrent_close_and_is_rejected(
    make_session: async_sessionmaker[AsyncSession],
    committed_request_id: uuid.UUID,
) -> None:
    async with make_session() as first_session, make_session() as second_session:
        locked_request = await GemRequestRepository(first_session).get_for_update(
            committed_request_id
        )
        assert locked_request is not None

        second_update = asyncio.create_task(
            build_service(second_session).update_request(
                committed_request_id,
                BUYER_ID,
                GemRequestUpdate.model_validate({"city": "Dubai"}),
            )
        )
        await asyncio.sleep(WAIT_FOR_LOCK_SECONDS)
        assert not second_update.done()

        locked_request.status = RequestStatus.CLOSED
        await first_session.commit()

        with pytest.raises(ConflictError, match="closed"):
            await second_update


async def test_get_for_update_rereads_row_already_loaded_in_session(
    make_session: async_sessionmaker[AsyncSession],
    committed_request_id: uuid.UUID,
) -> None:
    async with make_session() as reader_session, make_session() as writer_session:
        repository = GemRequestRepository(reader_session)
        stale_request = await repository.get(committed_request_id)
        assert stale_request is not None
        await reader_session.commit()

        writer_request = await writer_session.get(GemRequest, committed_request_id)
        assert writer_request is not None
        writer_request.status = RequestStatus.CLOSED
        await writer_session.commit()

        fresh_request = await repository.get_for_update(committed_request_id)

        assert fresh_request is stale_request
        assert fresh_request.status == RequestStatus.CLOSED
