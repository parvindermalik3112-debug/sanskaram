"""Secure file upload handling using Pillow for image validation & optimization + magic-byte checks."""

import hashlib
import io
import re
import time
import uuid
from pathlib import Path
from PIL import Image, ImageOps, UnidentifiedImageError
from django.conf import settings
from portal.helpers import sanitize_filename, utc_now_str
from portal.models import ManagedFile
from su_portal.middleware import ApiError


ALLOWED_FOLDERS = {"pdfs", "assignments", "people", "site", "general"}

DOC_ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".txt", ".zip"}
DOC_MIME_BY_EXT = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".txt": "text/plain",
    ".zip": "application/zip",
}

IMAGE_ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"}
IMAGE_MIME_BY_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}

SVG_XSS_RE = re.compile(r"<script\b|javascript:|on[a-z]+\s*=", re.IGNORECASE)
SVG_TAG_RE = re.compile(r"<svg[\s>]", re.IGNORECASE)

# Map Pillow format names to allowed extensions
PILLOW_VALID_FORMATS = {
    ".jpg": {"JPEG", "MPO"},
    ".jpeg": {"JPEG", "MPO"},
    ".png": {"PNG"},
    ".webp": {"WEBP"},
    ".gif": {"GIF"},
}


def _process_raster_image_with_pillow(raw_bytes: bytes, ext: str, storage_folder: str):
    """
    Validates raster images using Pillow, fixes EXIF orientation, strips potentially
    risky metadata, and downscales overly huge images while preserving quality & transparency.
    """
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ApiError(f"Invalid or corrupted image file: {exc}", status=400)

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            expected = PILLOW_VALID_FORMATS.get(ext, set())
            if expected and fmt not in expected:
                raise ApiError(
                    f"Image content ({fmt or 'unknown'}) does not match file extension ({ext}).",
                    status=400,
                )

            # Guard against decompression bombs
            width, height = img.size
            if width <= 0 or height <= 0:
                raise ApiError("Image has invalid dimensions.", status=400)

            max_w, max_h = settings.IMAGE_MAX_DIMENSIONS.get(storage_folder, (1800, 1800))

            # Preserve animated GIF frames untouched after verifying validity
            if ext == ".gif" and getattr(img, "is_animated", False):
                return raw_bytes, IMAGE_MIME_BY_EXT[".gif"]

            # Apply EXIF orientation (fixes sideways phone photos)
            img = ImageOps.exif_transpose(img)

            # Resize only if larger than target cap (never upscale)
            if img.width > max_w or img.height > max_h:
                resample = getattr(Image, "Resampling", Image).LANCZOS
                img.thumbnail((max_w, max_h), resample)

            out = io.BytesIO()
            if ext in (".jpg", ".jpeg"):
                if img.mode in ("RGBA", "LA", "P"):
                    bg = Image.new("RGB", img.size, (255, 255, 255))
                    rgba = img.convert("RGBA")
                    bg.paste(rgba, mask=rgba.split()[-1])
                    img = bg
                elif img.mode != "RGB":
                    img = img.convert("RGB")
                img.save(out, format="JPEG", quality=settings.IMAGE_QUALITY, optimize=True)
                return out.getvalue(), "image/jpeg"
            if ext == ".png":
                img.save(out, format="PNG", optimize=True)
                return out.getvalue(), "image/png"
            if ext == ".webp":
                img.save(out, format="WEBP", quality=settings.IMAGE_QUALITY)
                return out.getvalue(), "image/webp"
            if ext == ".gif":
                img.save(out, format="GIF")
                return out.getvalue(), "image/gif"
    except ApiError:
        raise
    except Exception:
        # Refuse corrupted image payloads
        raise ApiError("Could not process uploaded image file.", status=400)

    return raw_bytes, IMAGE_MIME_BY_EXT.get(ext, "application/octet-stream")


def _validate_document_bytes(raw_bytes: bytes, ext: str):
    if not raw_bytes:
        raise ApiError("Uploaded file is empty (0 bytes).", status=400)
    if ext == ".pdf":
        # Valid PDFs contain %PDF- within the first 1024 bytes (supports PDF 1.0–2.0)
        if b"%PDF-" not in raw_bytes[:1024]:
            raise ApiError("Invalid or corrupted PDF file (missing PDF header signature).", status=400)
    elif ext in (".docx", ".xlsx", ".pptx", ".zip"):
        if not raw_bytes[:2] == b"PK":
            raise ApiError(f"Invalid or corrupted {ext.upper()} archive.", status=400)


def _validate_svg_bytes(raw_bytes: bytes):
    try:
        text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise ApiError("Invalid SVG encoding.", status=400)
    if not SVG_TAG_RE.search(text):
        raise ApiError("Invalid SVG file.", status=400)
    if SVG_XSS_RE.search(text):
        raise ApiError(
            "SVG contains disallowed active content (scripts or event handlers).", status=400
        )


def save_uploaded_file(uploaded_file, storage_folder: str, user_id=None, mode="mixed", is_public=1):
    """
    Validates, optimizes (images via Pillow), stores on disk, and records in `files`.
    mode: 'pdf' | 'doc' | 'image' | 'mixed'
    """
    if storage_folder not in ALLOWED_FOLDERS:
        raise ApiError("Invalid storage folder.", status=400)

    orig_name = sanitize_filename(getattr(uploaded_file, "name", "file"))
    ext = Path(orig_name).suffix.lower()

    if mode == "pdf":
        allowed = {".pdf"}
    elif mode == "doc":
        allowed = DOC_ALLOWED_EXTENSIONS
    elif mode == "image":
        allowed = IMAGE_ALLOWED_EXTENSIONS
    else:
        allowed = DOC_ALLOWED_EXTENSIONS | IMAGE_ALLOWED_EXTENSIONS

    if ext not in allowed:
        allowed_list = ", ".join(sorted(allowed))
        raise ApiError(f'Unsupported file type "{ext or "unknown"}". Allowed: {allowed_list}', status=400)

    is_image = ext in IMAGE_ALLOWED_EXTENSIONS
    max_bytes = settings.MAX_IMAGE_BYTES if is_image else settings.MAX_PDF_BYTES
    if getattr(uploaded_file, "size", 0) > max_bytes:
        limit_mb = settings.MAX_IMAGE_SIZE_MB if is_image else settings.MAX_PDF_SIZE_MB
        kind = "images" if is_image else "documents"
        raise ApiError(f"File exceeds the maximum upload limit ({limit_mb} MB for {kind}).", status=413)

    raw_bytes = uploaded_file.read()
    if not raw_bytes:
        raise ApiError("Uploaded file is empty (0 bytes).", status=400)

    if ext == ".svg":
        _validate_svg_bytes(raw_bytes)
        final_bytes = raw_bytes
        mime_type = "image/svg+xml"
    elif is_image:
        final_bytes, mime_type = _process_raster_image_with_pillow(raw_bytes, ext, storage_folder)
    else:
        _validate_document_bytes(raw_bytes, ext)
        final_bytes = raw_bytes
        mime_type = DOC_MIME_BY_EXT.get(ext, "application/octet-stream")

    sha256 = hashlib.sha256(final_bytes).hexdigest()
    stored_name = f"{int(time.time() * 1000)}-{uuid.uuid4()}{ext}"
    dest_path = settings.UPLOAD_DIR / storage_folder / stored_name
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(final_bytes)

    row = ManagedFile.objects.create(
        original_name=orig_name,
        stored_name=stored_name,
        storage_folder=storage_folder,
        mime_type=mime_type,
        extension=ext,
        size_bytes=len(final_bytes),
        sha256=sha256,
        is_public=1 if is_public else 0,
        uploaded_by_id=user_id,
        created_at=utc_now_str(),
    )

    return {
        "id": row.id,
        "original_name": row.original_name,
        "mime_type": row.mime_type,
        "extension": row.extension,
        "size_bytes": row.size_bytes,
        "view_url": f"/api/files/{row.id}",
        "download_url": f"/api/files/{row.id}?download=1",
    }
