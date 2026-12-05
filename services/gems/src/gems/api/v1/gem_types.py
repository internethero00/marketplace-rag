import uuid

from fastapi import APIRouter, Depends, status

from gems.api.deps import GemTypeServiceDep, get_admin_user
from gems.schemas.gem_type import (
    GemAttributeCreate,
    GemAttributeRead,
    GemTypeCreate,
    GemTypeRead,
    GemTypeUpdate,
)

router = APIRouter(prefix="/gem-types", tags=["gem types"])


@router.get("")
async def list_gem_types(
    service: GemTypeServiceDep,
    include_inactive: bool = False,
) -> list[GemTypeRead]:
    gem_types = await service.list_gem_types(include_inactive)
    return [GemTypeRead.model_validate(gem_type) for gem_type in gem_types]


@router.get("/{gem_type_id}")
async def get_gem_type(gem_type_id: uuid.UUID, service: GemTypeServiceDep) -> GemTypeRead:
    gem_type = await service.get_gem_type(gem_type_id)
    return GemTypeRead.model_validate(gem_type)


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(get_admin_user)])
async def create_gem_type(data: GemTypeCreate, service: GemTypeServiceDep) -> GemTypeRead:
    gem_type = await service.create_gem_type(data)
    return GemTypeRead.model_validate(gem_type)


@router.patch("/{gem_type_id}", dependencies=[Depends(get_admin_user)])
async def update_gem_type(
    gem_type_id: uuid.UUID,
    data: GemTypeUpdate,
    service: GemTypeServiceDep,
) -> GemTypeRead:
    gem_type = await service.update_gem_type(gem_type_id, data)
    return GemTypeRead.model_validate(gem_type)


@router.delete(
    "/{gem_type_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(get_admin_user)],
)
async def delete_gem_type(gem_type_id: uuid.UUID, service: GemTypeServiceDep) -> None:
    await service.delete_gem_type(gem_type_id)


@router.post(
    "/{gem_type_id}/colors",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_admin_user)],
)
async def add_color(
    gem_type_id: uuid.UUID,
    data: GemAttributeCreate,
    service: GemTypeServiceDep,
) -> GemAttributeRead:
    color = await service.add_color(gem_type_id, data)
    return GemAttributeRead.model_validate(color)


@router.delete(
    "/{gem_type_id}/colors/{color_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(get_admin_user)],
)
async def delete_color(
    gem_type_id: uuid.UUID,
    color_id: uuid.UUID,
    service: GemTypeServiceDep,
) -> None:
    await service.delete_color(gem_type_id, color_id)


@router.post(
    "/{gem_type_id}/treatments",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_admin_user)],
)
async def add_treatment(
    gem_type_id: uuid.UUID,
    data: GemAttributeCreate,
    service: GemTypeServiceDep,
) -> GemAttributeRead:
    treatment = await service.add_treatment(gem_type_id, data)
    return GemAttributeRead.model_validate(treatment)


@router.delete(
    "/{gem_type_id}/treatments/{treatment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(get_admin_user)],
)
async def delete_treatment(
    gem_type_id: uuid.UUID,
    treatment_id: uuid.UUID,
    service: GemTypeServiceDep,
) -> None:
    await service.delete_treatment(gem_type_id, treatment_id)
