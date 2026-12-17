import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from gems.api.deps import ActiveUser, GemRequestServiceDep
from gems.models import GemRequest, RequestStatus
from gems.schemas.common import Page
from gems.schemas.gem_request import GemRequestCreate, GemRequestRead, GemRequestUpdate

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

router = APIRouter(prefix="/requests", tags=["requests"])


def to_read_for_viewer(gem_request: GemRequest, viewer_id: uuid.UUID) -> GemRequestRead:
    request_read = GemRequestRead.model_validate(gem_request)
    is_owner = gem_request.buyer_id == viewer_id
    if gem_request.hide_profile and not is_owner:
        request_read.buyer_id = None
    return request_read


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_request(
    data: GemRequestCreate,
    user: ActiveUser,
    service: GemRequestServiceDep,
) -> GemRequestRead:
    gem_request = await service.create_request(user.id, data)
    return GemRequestRead.model_validate(gem_request)


@router.get("/my")
async def list_my_requests(
    user: ActiveUser,
    service: GemRequestServiceDep,
    request_status: Annotated[RequestStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[GemRequestRead]:
    requests, total = await service.list_my_requests(user.id, request_status, limit, offset)
    return Page(
        items=[GemRequestRead.model_validate(gem_request) for gem_request in requests],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{request_id}")
async def get_request(
    request_id: uuid.UUID,
    user: ActiveUser,
    service: GemRequestServiceDep,
) -> GemRequestRead:
    gem_request = await service.get_visible_request(request_id, user.id)
    return to_read_for_viewer(gem_request, user.id)


@router.patch("/{request_id}")
async def update_request(
    request_id: uuid.UUID,
    data: GemRequestUpdate,
    user: ActiveUser,
    service: GemRequestServiceDep,
) -> GemRequestRead:
    gem_request = await service.update_request(request_id, user.id, data)
    return GemRequestRead.model_validate(gem_request)


@router.post("/{request_id}/close")
async def close_request(
    request_id: uuid.UUID,
    user: ActiveUser,
    service: GemRequestServiceDep,
) -> GemRequestRead:
    gem_request = await service.close_request(request_id, user.id)
    return GemRequestRead.model_validate(gem_request)
