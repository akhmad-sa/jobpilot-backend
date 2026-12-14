from datetime import datetime, timedelta, timezone
from typing import Any
import jwt
from cryptography.fernet import Fernet
from passlib.context import CryptContext
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator
from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
ALGORITHM = "HS256"
SENSITIVE_KEYS = ("access_token", "refresh_token", "password", "client_secret")

def get_fernet() -> Fernet:
    if not settings.ENCRYPTION_KEY:
        raise ValueError("ENCRYPTION_KEY belum dikonfigurasi di .env")
    return Fernet(settings.ENCRYPTION_KEY.encode())

def encrypt_secret(plain_text: str) -> str:
    return get_fernet().encrypt(plain_text.encode()).decode()

def decrypt_secret(cipher_text: str) -> str:
    return get_fernet().decrypt(cipher_text.encode()).decode()

class EncryptedJSON(TypeDecorator):
    """Tipe kolom JSONB yang otomatis mengenkripsi kunci sensitif saat write dan mendekripsi saat read."""
    impl = JSONB
    cache_ok = True

    def process_bind_param(self, value: dict | None, dialect) -> dict | None:
        if value is None:
            return None
        encrypted = dict(value)
        for key in SENSITIVE_KEYS:
            if encrypted.get(key):
                encrypted[key] = encrypt_secret(str(encrypted[key]))
        return encrypted

    def process_result_value(self, value: dict | None, dialect) -> dict | None:
        if value is None:
            return None
        decrypted = dict(value)
        for key in SENSITIVE_KEYS:
            if decrypted.get(key):
                decrypted[key] = decrypt_secret(str(decrypted[key]))
        return decrypted

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(subject: str | Any, tenant_id: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode = {"exp": expire, "sub": str(subject), "tenant_id": str(tenant_id)}
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)