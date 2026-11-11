"""Fernet encryption for tokens and resumable-session references.

The key is read from STUDIO_ENCRYPTION_KEY or a key file outside the repository. A missing key is only ever CREATED when
the caller explicitly allows it (first run, no encrypted data yet); we never silently replace a key, because that would make
existing encrypted tokens unreadable."""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class KeyMissingError(RuntimeError):
    pass


class Cipher:
    def __init__(self, key: bytes) -> None:
        self._f = Fernet(key)

    def encrypt(self, plaintext: str) -> str:
        return self._f.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        try:
            return self._f.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken as e:
            raise KeyMissingError("Stored secret cannot be decrypted with the current encryption key.") from e


def load_cipher(key: str | None, key_path: Path, *, create_if_missing: bool) -> Cipher:
    if key:
        return Cipher(key.encode())
    if key_path.exists():
        return Cipher(key_path.read_bytes().strip())
    if not create_if_missing:
        raise KeyMissingError(f"Encryption key not found at {key_path}; refusing to create a new one because encrypted data may exist.")
    key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    new = Fernet.generate_key()
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(new)
    return Cipher(new)
