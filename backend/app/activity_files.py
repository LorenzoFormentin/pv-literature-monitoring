"""Publish and verify immutable activity export bytes."""

import hashlib
import os
import re
import stat
from pathlib import Path
from uuid import uuid4

from app.models import ActivityExportArtifact

MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
_KEY = re.compile(r"[0-9a-f]{32}\.(docx|json)")


def _directory(root: Path) -> Path:
    directory = root.resolve() / "activity-exports"
    if directory.is_symlink():
        raise OSError("Invalid activity storage directory")
    return directory


def publish(root: Path, format_name: str, data: bytes) -> tuple[str, int, str]:
    if not data or len(data) > MAX_ARTIFACT_BYTES:
        raise OSError("Activity artifact exceeds storage limits")
    extension = {"word": "docx", "json": "json"}[format_name]
    directory = _directory(root)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = f"{uuid4().hex}.{extension}"
    temp = directory / f".{key}.tmp"
    with temp.open("xb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temp, directory / key)
    return key, len(data), hashlib.sha256(data).hexdigest()


def verified_bytes(root: Path, artifact: ActivityExportArtifact) -> bytes:
    key = artifact.storage_key
    expected = {"word": ".docx", "json": ".json"}.get(artifact.format)
    if (
        not key
        or not _KEY.fullmatch(key)
        or not expected
        or not key.endswith(expected)
        or artifact.size is None
        or not 1 <= artifact.size <= MAX_ARTIFACT_BYTES
    ):
        raise OSError("Invalid activity artifact metadata")
    path = _directory(root) / key
    if not stat.S_ISREG(path.lstat().st_mode):
        raise OSError("Invalid activity artifact file type")
    descriptor = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NONBLOCK", 0),
    )
    with os.fdopen(descriptor, "rb") as file:
        actual = os.fstat(file.fileno())
        current = path.lstat()
        if (
            not stat.S_ISREG(actual.st_mode)
            or not stat.S_ISREG(current.st_mode)
            or not os.path.samestat(actual, current)
            or actual.st_size != artifact.size
        ):
            raise OSError("Activity artifact changed")
        data = file.read(artifact.size + 1)
    if len(data) != artifact.size or hashlib.sha256(data).hexdigest() != artifact.sha256:
        raise OSError("Activity artifact verification failed")
    return data
