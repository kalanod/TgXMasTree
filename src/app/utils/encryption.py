from cryptography.fernet import Fernet

from app.utils.Settings import ENCRYPTION_KEY_FILE, load_secret


def encrypt(value: bytes) -> bytes:
    return Fernet(load_secret(ENCRYPTION_KEY_FILE)).encrypt(value)


def decrypt(value: bytes) -> bytes:
    return Fernet(load_secret(ENCRYPTION_KEY_FILE)).decrypt(value)
