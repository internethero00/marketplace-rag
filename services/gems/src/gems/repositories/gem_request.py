import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, UnaryExpression, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from gems.models import GemRequest, RequestStatus
from gems.schemas.gem_request import FeedSort, GemRequestFeedQuery

FEED_ORDERING: dict[FeedSort, tuple[UnaryExpression[Any], ...]] = {
    FeedSort.NEWEST: (GemRequest.created_at.desc(), GemRequest.id.desc()),
    FeedSort.EXPIRING_SOON: (GemRequest.expires_at.asc(), GemRequest.id.asc()),
    FeedSort.BUDGET_DESC: (GemRequest.price_to.desc().nulls_last(), GemRequest.id.desc()),
}


def range_overlaps(
    lower_column: InstrumentedAttribute[Decimal | None],
    upper_column: InstrumentedAttribute[Decimal | None],
    filter_min: Decimal | None,
    filter_max: Decimal | None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if filter_max is not None:
        conditions.append(or_(lower_column.is_(None), lower_column <= filter_max))
    if filter_min is not None:
        conditions.append(or_(upper_column.is_(None), upper_column >= filter_min))
    return conditions


class GemRequestRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, request_id: uuid.UUID) -> GemRequest | None:
        return await self.session.get(GemRequest, request_id)

    async def get_for_update(self, request_id: uuid.UUID) -> GemRequest | None:
        query = (
            select(GemRequest)
            .where(GemRequest.id == request_id)
            .with_for_update(of=GemRequest)
            .execution_options(populate_existing=True)
        )
        return await self.session.scalar(query)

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

    async def list_feed(
        self,
        viewer_id: uuid.UUID,
        feed_query: GemRequestFeedQuery,
    ) -> Sequence[GemRequest]:
        query = (
            self._feed_query(viewer_id, feed_query)
            .order_by(*FEED_ORDERING[feed_query.sort])
            .limit(feed_query.limit)
            .offset(feed_query.offset)
        )
        result = await self.session.scalars(query)
        return result.all()

    async def count_feed(self, viewer_id: uuid.UUID, feed_query: GemRequestFeedQuery) -> int:
        filtered_requests = self._feed_query(viewer_id, feed_query).subquery()
        query = select(func.count()).select_from(filtered_requests)
        total = await self.session.scalar(query)
        return total or 0

    def _feed_query(
        self,
        viewer_id: uuid.UUID,
        feed_query: GemRequestFeedQuery,
    ) -> Select[GemRequest]:
        conditions: list[ColumnElement[bool]] = [
            GemRequest.status == RequestStatus.ACTIVE,
            GemRequest.expires_at > func.now(),
            GemRequest.buyer_id != viewer_id,
        ]

        exact_filters = {
            GemRequest.gem_type_id: feed_query.gem_type_id,
            GemRequest.shape_id: feed_query.shape_id,
            GemRequest.color_id: feed_query.color_id,
            GemRequest.treatment_id: feed_query.treatment_id,
            GemRequest.quantity_type: feed_query.quantity_type,
            GemRequest.certificate_required: feed_query.certificate_required,
            GemRequest.price_type: feed_query.price_type,
        }
        for column, value in exact_filters.items():
            if value is not None:
                conditions.append(column == value)

        if feed_query.city is not None:
            conditions.append(func.lower(GemRequest.city) == feed_query.city.lower())

        conditions.extend(
            range_overlaps(
                GemRequest.weight_from,
                GemRequest.weight_to,
                feed_query.weight_min,
                feed_query.weight_max,
            )
        )
        conditions.extend(
            range_overlaps(
                GemRequest.price_from,
                GemRequest.price_to,
                feed_query.price_min,
                feed_query.price_max,
            )
        )

        return select(GemRequest).where(*conditions)
