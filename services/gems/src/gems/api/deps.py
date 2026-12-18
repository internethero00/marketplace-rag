from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from gems.auth.tokens import Role, TokenUser, TokenVerifier, UserStatus
from gems.core.config import get_settings
from gems.core.exceptions import AuthenticationError, ForbiddenError
from gems.db.session import get_session
from gems.repositories.gem_request import GemRequestRepository
from gems.repositories.gem_type import GemTypeRepository
from gems.repositories.shape import ShapeRepository
from gems.services.gem_request import GemRequestService
from gems.services.gem_type import GemTypeService
from gems.services.shape import ShapeService

SessionDep = Annotated[AsyncSession, Depends(get_session)]

bearer_scheme = HTTPBearer(auto_error=False)
BearerCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


@lru_cache
def build_token_verifier() -> TokenVerifier:
    settings = get_settings()
    if settings.jwt_public_key_path is None:
        raise RuntimeError("JWT_PUBLIC_KEY_PATH is not configured")

    public_key_pem = settings.jwt_public_key_path.read_text(encoding="utf-8")
    return TokenVerifier(
        public_key_pem,
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
    )


def get_token_verifier() -> TokenVerifier:
    return build_token_verifier()


TokenVerifierDep = Annotated[TokenVerifier, Depends(get_token_verifier)]


def get_current_user(credentials: BearerCredentials, verifier: TokenVerifierDep) -> TokenUser:
    if credentials is None:
        raise AuthenticationError("Not authenticated")
    return verifier.verify(credentials.credentials)


CurrentUser = Annotated[TokenUser, Depends(get_current_user)]


def get_active_user(user: CurrentUser) -> TokenUser:
    if user.status != UserStatus.ACTIVE:
        raise ForbiddenError("User account is not active")
    return user


ActiveUser = Annotated[TokenUser, Depends(get_active_user)]


def get_admin_user(user: ActiveUser) -> TokenUser:
    if user.role != Role.ADMIN:
        raise ForbiddenError("Admin role required")
    return user


AdminUser = Annotated[TokenUser, Depends(get_admin_user)]


def get_gem_type_repository(session: SessionDep) -> GemTypeRepository:
    return GemTypeRepository(session)


GemTypeRepositoryDep = Annotated[GemTypeRepository, Depends(get_gem_type_repository)]


def get_gem_type_service(
    session: SessionDep,
    repository: GemTypeRepositoryDep,
) -> GemTypeService:
    return GemTypeService(session, repository)


GemTypeServiceDep = Annotated[GemTypeService, Depends(get_gem_type_service)]


def get_shape_repository(session: SessionDep) -> ShapeRepository:
    return ShapeRepository(session)


ShapeRepositoryDep = Annotated[ShapeRepository, Depends(get_shape_repository)]


def get_shape_service(
    session: SessionDep,
    repository: ShapeRepositoryDep,
) -> ShapeService:
    return ShapeService(session, repository)


ShapeServiceDep = Annotated[ShapeService, Depends(get_shape_service)]


def get_gem_request_repository(session: SessionDep) -> GemRequestRepository:
    return GemRequestRepository(session)


GemRequestRepositoryDep = Annotated[GemRequestRepository, Depends(get_gem_request_repository)]


def get_gem_request_service(
    session: SessionDep,
    repository: GemRequestRepositoryDep,
    gem_type_repository: GemTypeRepositoryDep,
    shape_repository: ShapeRepositoryDep,
) -> GemRequestService:
    return GemRequestService(session, repository, gem_type_repository, shape_repository)


GemRequestServiceDep = Annotated[GemRequestService, Depends(get_gem_request_service)]
