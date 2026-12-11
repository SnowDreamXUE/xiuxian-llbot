"""Encryption for credentials stored by the multi-account application."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from .settings import Settings


class SecretBox:
    def __init__(self, settings: Settings):
        digest = hashlib.sha256(settings.app_secret_key.encode()).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(digest))

    def encrypt(self, plaintext: str) -> bytes:
        return self._fernet.encrypt(plaintext.encode("utf-8"))

    def decrypt(self, ciphertext: bytes) -> str:
        try:
            return self._fernet.decrypt(bytes(ciphertext)).decode("utf-8")
        except InvalidToken as error:
            raise RuntimeError("Unable to decrypt a secret. Check APP_SECRET_KEY.") from error
