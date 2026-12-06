"""Encrypted file storage for uploaded documents (SPEC §9: encrypted at rest).

Files are encrypted with Fernet (AES-128-CBC + HMAC) using STORAGE_KEY and saved
under STORAGE_DIR/documents/<uuid>.bin. Only the server can read them back.
"""

import uuid
from pathlib import Path

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _fernet() -> Fernet:
    return Fernet(get_settings().storage_key.encode())


def _folder() -> Path:
    folder = Path(get_settings().storage_dir) / "documents"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save_encrypted(data: bytes) -> str:
    path = _folder() / f"{uuid.uuid4().hex}.bin"
    path.write_bytes(_fernet().encrypt(data))
    return str(path)


def load_decrypted(path: str) -> bytes:
    return _fernet().decrypt(Path(path).read_bytes())


def delete_file(path: str | None) -> None:
    if path:
        Path(path).unlink(missing_ok=True)
