import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

SECRETS_DIR = Path(__file__).resolve().parent.parent / "secrets"
PRIVATE_KEY_PATH = SECRETS_DIR / "jwt_private.pem"
PUBLIC_KEY_PATH = SECRETS_DIR / "jwt_public.pem"
KEY_SIZE_BITS = 2048


def main() -> None:
    overwrite = "--force" in sys.argv
    if PRIVATE_KEY_PATH.exists() and not overwrite:
        print(f"Keys already exist in {SECRETS_DIR}. Use --force to regenerate.")
        return

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=KEY_SIZE_BITS)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    SECRETS_DIR.mkdir(exist_ok=True)
    PRIVATE_KEY_PATH.write_bytes(private_pem)
    PUBLIC_KEY_PATH.write_bytes(public_pem)
    print(f"Created {PRIVATE_KEY_PATH} and {PUBLIC_KEY_PATH}")


if __name__ == "__main__":
    main()
