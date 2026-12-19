import math
import mimetypes
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from fastapi import UploadFile

STORED_NAME_SEPARATOR = "__"


def _files_root() -> Path:
    from .config import get_settings

    base_dir = Path(__file__).resolve().parent.parent
    root = Path(get_settings().files_dir)
    if not root.is_absolute():
        root = base_dir / root
    root.mkdir(parents=True, exist_ok=True)
    return root


def _resolve_root(files_dir: Optional[Union[str, Path]] = None) -> Path:
    if files_dir is None:
        return _files_root()
    base_dir = Path(__file__).resolve().parent.parent
    root = Path(files_dir)
    if not root.is_absolute():
        root = base_dir / root
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_user_id(user_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", user_id)


def get_user_dir(
    user_id: str,
    create: bool = False,
    files_dir: Optional[Union[str, Path]] = None,
) -> Path:
    user_dir = _resolve_root(files_dir) / _safe_user_id(user_id)
    if create:
        user_dir.mkdir(parents=True, exist_ok=True)
    return user_dir


def sanitize_filename(name: Optional[str]) -> str:
    base = Path(name or "").name
    return base if base else "file"


def build_stored_name(file_id: str, original_name: str) -> str:
    safe_name = sanitize_filename(original_name)
    return f"{file_id}{STORED_NAME_SEPARATOR}{safe_name}"


def split_stored_name(stored_name: str) -> str:
    if STORED_NAME_SEPARATOR in stored_name:
        return stored_name.split(STORED_NAME_SEPARATOR, 1)[1] or stored_name
    return stored_name


def split_file_id(stored_name: str) -> str:
    if STORED_NAME_SEPARATOR in stored_name:
        return stored_name.split(STORED_NAME_SEPARATOR, 1)[0] or stored_name
    return stored_name


def resolve_user_file(
    user_id: str,
    filename: str,
    files_dir: Optional[Union[str, Path]] = None,
) -> Optional[Path]:
    user_dir = get_user_dir(user_id, create=False, files_dir=files_dir)
    if not user_dir.exists():
        return None
    candidate = (user_dir / filename).resolve()
    try:
        candidate.relative_to(user_dir.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def list_user_files(
    user_id: str,
    files_dir: Optional[Union[str, Path]] = None,
) -> List[Path]:
    user_dir = get_user_dir(user_id, create=False, files_dir=files_dir)
    if not user_dir.exists():
        return []
    return [path for path in user_dir.iterdir() if path.is_file()]


def guess_mime_type(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    return mime or "application/octet-stream"


def format_file_size(bytes_size: int) -> str:
    if bytes_size <= 0:
        return "0 B"
    k = 1024
    sizes = ["B", "KB", "MB", "GB"]
    i = int(min(len(sizes) - 1, math.floor(math.log(bytes_size, k))))
    value = bytes_size / (k ** i)
    value_str = f"{value:.1f}".rstrip("0").rstrip(".")
    return f"{value_str} {sizes[i]}"


def save_upload(
    user_id: str,
    upload: UploadFile,
    files_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    file_id = uuid.uuid4().hex
    stored_name = build_stored_name(file_id, upload.filename or "file")
    destination = get_user_dir(user_id, create=True, files_dir=files_dir) / stored_name
    with destination.open("wb") as buffer:
        shutil.copyfileobj(upload.file, buffer)
    size_bytes = destination.stat().st_size
    content_type = upload.content_type or guess_mime_type(destination)
    return {
        "id": file_id,
        "filename": stored_name,
        "name": split_stored_name(stored_name),
        "size_bytes": size_bytes,
        "type": content_type,
    }


def delete_user_files(
    user_id: str,
    files_dir: Optional[Union[str, Path]] = None,
) -> None:
    user_dir = get_user_dir(user_id, create=False, files_dir=files_dir)
    if not user_dir.exists():
        return
    root = _resolve_root(files_dir).resolve()
    user_dir_resolved = user_dir.resolve()
    if user_dir_resolved == root:
        return
    if not user_dir_resolved.is_relative_to(root):
        return
    shutil.rmtree(user_dir_resolved)
