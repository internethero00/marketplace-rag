from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI

from conftest import generate_private_key, public_key_pem
from gems import main
from gems.auth.tokens import TokenVerifier, create_token_verifier
from gems.core.config import Settings, get_settings


def settings_with_key_path(key_path: Path | None) -> Settings:
    return get_settings().model_copy(update={"jwt_public_key_path": key_path})


def write_key_file(tmp_path: Path, content: str) -> Path:
    key_path = tmp_path / "jwt_public.pem"
    key_path.write_text(content, encoding="utf-8")
    return key_path


def ec_public_key_pem() -> str:
    public_key = ec.generate_private_key(ec.SECP256R1()).public_key()
    public_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return public_bytes.decode()


def test_valid_rsa_key_creates_verifier(tmp_path: Path) -> None:
    key_path = write_key_file(tmp_path, public_key_pem(generate_private_key()))

    verifier = create_token_verifier(settings_with_key_path(key_path))

    assert isinstance(verifier, TokenVerifier)


def test_missing_key_setting_fails(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="JWT_PUBLIC_KEY_PATH is not configured"):
        create_token_verifier(settings_with_key_path(None))


def test_missing_key_file_fails(tmp_path: Path) -> None:
    missing_path = tmp_path / "absent.pem"

    with pytest.raises(RuntimeError, match="Cannot read JWT public key"):
        create_token_verifier(settings_with_key_path(missing_path))


@pytest.mark.parametrize(
    "key_content",
    [
        pytest.param("not a pem", id="garbage"),
        pytest.param(ec_public_key_pem(), id="not an RSA key"),
    ],
)
def test_invalid_key_file_fails(tmp_path: Path, key_content: str) -> None:
    key_path = write_key_file(tmp_path, key_content)

    with pytest.raises(RuntimeError, match="not a valid RSA public key"):
        create_token_verifier(settings_with_key_path(key_path))


async def test_application_does_not_start_without_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broken_settings = settings_with_key_path(tmp_path / "absent.pem")
    monkeypatch.setattr(main, "get_settings", lambda: broken_settings)

    with pytest.raises(RuntimeError, match="Cannot read JWT public key"):
        async with main.lifespan(FastAPI()):
            pass


async def test_application_start_puts_verifier_into_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key_path = write_key_file(tmp_path, public_key_pem(generate_private_key()))
    monkeypatch.setattr(main, "get_settings", lambda: settings_with_key_path(key_path))
    application = FastAPI()

    async with main.lifespan(application):
        assert isinstance(application.state.token_verifier, TokenVerifier)
