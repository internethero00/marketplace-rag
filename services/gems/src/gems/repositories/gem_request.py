import uuid
from collections.abc import Sequence

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gems.models import GemRequest, RequestStatus


class GemRequestRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, request_id: uuid.UUID) -> GemRequest | None:
        return await self.session.get(GemRequest, request_id)

    def add(self, gem_request: GemRequest) -> None:
        self.session.add(gem_request)

    async def list_by_buyer(
        self,
        buyer_id: uuid.UUID,
        status: RequestStatus | None,
        limit: int,
        offset: int,
    ) -> Sequence[GemRequest]:
        query = (
            self._buyer_requests_query(buyer_id, status)
            .order_by(GemRequest.created_at.desc(), GemRequest.id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.scalars(query)
        return result.all()

    async def count_by_buyer(self, buyer_id: uuid.UUID, status: RequestStatus | None) -> int:
        filtered_requests = self._buyer_requests_query(buyer_id, status).subquery()
        query = select(func.count()).select_from(filtered_requests)
        total = await self.session.scalar(query)
        return total or 0

    def _buyer_requests_query(
        self,
        buyer_id: uuid.UUID,
        status: RequestStatus | None,
    ) -> Select[GemRequest]:
        query = select(GemRequest).where(GemRequest.buyer_id == buyer_id)
        if status is not None:
            query = query.where(GemRequest.status == status)
        return query
