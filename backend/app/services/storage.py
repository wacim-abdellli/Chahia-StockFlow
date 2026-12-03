"""Immutable local file storage and image validation helpers."""

import hashlib
import io
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from app.core.config import get_settings

ALLOWED_IMAGE_FORMATS: dict[str, tuple[str, str]] = {
    "JPEG": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}
MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_IMAGE_PIXELS = 40_000_000  # 40 MP hard ceiling against decompression bombs
UPLOAD_CHUNK_BYTES = 256 * 1024


@dataclass(frozen=True)
class StoredFileInfo:
    """Metadata for a persisted immutable attachment."""

    relative_path: str
    mime_type: str
    byte_size: int
    sha256: str


async def read_upload_limited(upload_file: UploadFile, max_bytes: int) -> bytes:
    """Stream an UploadFile in chunks and abort before buffering oversized payloads."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload_file.read(UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ValueError(f"Uploaded file exceeds {max_bytes // (1024 * 1024)} MB limit")
        chunks.append(chunk)
    return b"".join(chunks)


def validate_image_bytes(content: bytes) -> tuple[str, str]:
    """Validate non-empty image bytes via Pillow header inspection and pixel cap."""
    if not content:
        raise ValueError("Uploaded image is empty")
    if len(content) > MAX_IMAGE_BYTES:
        raise ValueError("Uploaded image exceeds 15 MB limit")

    previous_max_pixels = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(io.BytesIO(content)) as img:
            width, height = img.size
            if width <= 0 or height <= 0 or (width * height) > MAX_IMAGE_PIXELS:
                raise ValueError("Uploaded image dimensions exceed maximum safe pixel limit")
            fmt = (img.format or "").upper()
            img.verify()
    except Image.DecompressionBombError as exc:
        raise ValueError("Uploaded image exceeds maximum safe pixel limit") from exc
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Invalid or corrupted image file") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_max_pixels

    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise ValueError(f"Unsupported image format '{fmt}'; allowed: JPEG, PNG, WEBP")
    return ALLOWED_IMAGE_FORMATS[fmt]


def compute_sha256(content: bytes) -> str:
    """Return lowercase SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(content).hexdigest()


def _safe_storage_root(storage_root: str | None = None) -> Path:
    root = Path(storage_root or get_settings().storage_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_document_attachment(
    *,
    document_id: UUID,
    kind: str,
    content: bytes,
    ext: str,
    mime_type: str,
    storage_root: str | None = None,
) -> StoredFileInfo:
    """Write attachment bytes immutably under `<storage_root>/documents/<document_id>/`."""
    root = _safe_storage_root(storage_root)
    safe_kind = "".join(ch for ch in kind if ch.isalnum() or ch in {"_", "-"})
    if not safe_kind:
        raise ValueError("Invalid attachment kind")

    doc_dir = (root / "documents" / str(document_id)).resolve()
    if root not in doc_dir.parents:
        raise ValueError("Unsafe storage path")
    doc_dir.mkdir(parents=True, exist_ok=True)

    sha_hex = compute_sha256(content)
    filename = f"{safe_kind}_{sha_hex[:12]}{ext}"
    target = (doc_dir / filename).resolve()
    if doc_dir not in target.parents:
        raise ValueError("Unsafe attachment filename")

    if not target.exists():
        target.write_bytes(content)

    return StoredFileInfo(
        relative_path=str(target.relative_to(root).as_posix()),
        mime_type=mime_type,
        byte_size=len(content),
        sha256=sha_hex,
    )


def read_attachment_bytes(relative_path: str, storage_root: str | None = None) -> bytes:
    """Read persisted attachment bytes safely within `storage_root`."""
    root = _safe_storage_root(storage_root)
    target = (root / relative_path).resolve()
    if root not in target.parents or not target.is_file():
        raise FileNotFoundError("Attachment file not found")
    return target.read_bytes()
