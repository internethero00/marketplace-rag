import enum
import uuid
from typing import Literal

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import BaseModel, ValidationError

from gems.core.exceptions import AuthenticationError

ALGORITHM = "RS256"
REQUIRED_CLAIMS = ["sub", "role", "status", "type", "iss", "aud", "exp"]
CLOCK_SKEW_SECONDS = 10


class Role(enum.StrEnum):
    USER = "user"
    MODERATOR = "moderator"
    ADMIN = "admin"


class UserStatus(enum.StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    REJECTED = "rejected"
    BLOCKED = "blocked"


class AccessTokenClaims(BaseModel):
    sub: uuid.UUID
    role: Role
    status: UserStatus
    type: Literal["access"]


class TokenUser(BaseModel):
    id: uuid.UUID
    role: Role
    status: UserStatus


class TokenVerifier:
    def __init__(self, public_key_pem: str, issuer: str, audience: str) -> None:
        public_key = load_pem_public_key(public_key_pem.encode())
        if not isinstance(public_key, RSAPublicKey):
            raise ValueError("JWT public key must be an RSA key")

        self.public_key = public_key
        self.issuer = issuer
        self.audience = audience

    def verify(self, token: str) -> TokenUser:
        try:
            payload = jwt.decode(
                token,
                self.public_key,
                algorithms=[ALGORITHM],
                issuer=self.issuer,
                audience=self.audience,
                leeway=CLOCK_SKEW_SECONDS,
                options={"require": REQUIRED_CLAIMS},
            )
        except jwt.InvalidTokenError as error:
            raise AuthenticationError("Invalid or expired token") from error

        try:
            claims = AccessTokenClaims.model_validate(payload)
        except ValidationError as error:
            raise AuthenticationError("Invalid token claims") from error

        return TokenUser(id=claims.sub, role=claims.role, status=claims.status)
