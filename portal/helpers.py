"""Reusable validation, formatting, audit logging, and safe file cleanup helpers."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from django.conf import settings
from django.db import connection
from portal.models import AuditLog, ManagedFile


EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def slugify_str(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(value or "").lower().strip()).strip("-")
    return s[:80] or "item"


def clean_str(value, max_len=500) -> str:
    if value is None:
        return ""
    return str(value).strip()[:max_len]


def clean_nullable_int(value):
    if value is None or value == "" or value == "null":
        return None
    try:
        n = int(value)
        return n if n > 0 else None
    except (ValueError, TypeError):
        return None


def clean_bool_int(value, default=0) -> int:
    if value is None or value == "":
        return 1 if default else 0
    if isinstance(value, bool):
        return 1 if value else 0
    if str(value).lower() in ("1", "true", "on", "yes"):
        return 1
    return 0


def parse_pagination(params, default_limit=12, max_limit=100):
    try:
        page = max(1, int(params.get("page", 1)))
    except (ValueError, TypeError):
        page = 1
    try:
        limit = min(max_limit, max(1, int(params.get("limit", default_limit))))
    except (ValueError, TypeError):
        limit = default_limit
    offset = (page - 1) * limit
    return page, limit, offset


def is_valid_email(email: str) -> bool:
    return bool(EMAIL_RE.match(str(email or "").strip()))


def is_valid_url(url: str) -> bool:
    if not url:
        return True
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def is_safe_date(value: str) -> bool:
    if not value:
        return True
    return bool(DATE_RE.match(str(value).strip()))


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\r\n"]', "", str(name or "file"))
    cleaned = re.sub(r"[^a-zA-Z0-9._\-() ]+", "_", cleaned).strip()
    return cleaned[:180] or "file"


def format_file_meta(file_obj):
    if not file_obj:
        return None
    return {
        "id": file_obj.id,
        "original_name": file_obj.original_name or "",
        "mime_type": file_obj.mime_type or "",
        "extension": file_obj.extension or "",
        "size_bytes": file_obj.size_bytes or 0,
        "view_url": f"/api/files/{file_obj.id}",
        "download_url": f"/api/files/{file_obj.id}?download=1",
    }


def log_audit(user_id=None, action="", entity_type="", entity_id=None, details="", ip_address=""):
    try:
        detail_str = details if isinstance(details, str) else json.dumps(details)
        AuditLog.objects.create(
            user_id=user_id,
            action=str(action)[:64],
            entity_type=str(entity_type)[:64],
            entity_id=int(entity_id) if entity_id is not None else None,
            details=detail_str[:2000],
            ip_address=str(ip_address or "")[:64],
            created_at=utc_now_str(),
        )
    except Exception:
        pass


def delete_file_if_unreferenced(file_id) -> bool:
    if not file_id:
        return False
    try:
        fid = int(file_id)
    except (ValueError, TypeError):
        return False
    if fid <= 0:
        return False

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM people WHERE photo_file_id = %s) +
                (SELECT COUNT(*) FROM documents WHERE file_id = %s) +
                (SELECT COUNT(*) FROM document_versions WHERE file_id = %s) +
                (SELECT COUNT(*) FROM assignments WHERE primary_file_id = %s) +
                (SELECT COUNT(*) FROM assignment_attachments WHERE file_id = %s) +
                (SELECT COUNT(*) FROM news_events WHERE image_file_id = %s OR attachment_file_id = %s) +
                (SELECT COUNT(*) FROM committees WHERE document_file_id = %s) +
                (SELECT COUNT(*) FROM site_settings WHERE setting_type = 'file_id' AND setting_value = %s)
            """,
            [fid, fid, fid, fid, fid, fid, fid, fid, str(fid)],
        )
        cnt = cursor.fetchone()[0]

    if cnt and cnt > 0:
        return False

    row = ManagedFile.objects.filter(id=fid).first()
    if not row:
        return False

    file_path = (settings.UPLOAD_DIR / row.storage_folder / row.stored_name).resolve()
    row.delete()

    if str(file_path).startswith(str(settings.UPLOAD_DIR.resolve()) + "/") and file_path.exists():
        try:
            file_path.unlink()
        except OSError:
            pass
    return True


def get_request_data(request) -> dict:
    """Reads JSON body for application/json or form fields for multipart/urlencoded."""
    content_type = (request.META.get("CONTENT_TYPE") or "").lower()
    if "application/json" in content_type:
        from su_portal.middleware import parse_json_body

        return parse_json_body(request)
    if request.method in ("PUT", "PATCH") and "multipart/form-data" in content_type:
        data, _ = _parse_multipart_if_needed(request)
        return data
    if request.method == "POST":
        return request.POST
    if request.method in ("PUT", "PATCH") and request.body:
        from su_portal.middleware import parse_json_body

        return parse_json_body(request)
    return {}


def _parse_multipart_if_needed(request):
    """Django only auto-parses multipart on POST; parse PUT/PATCH cleanly too."""
    if not hasattr(request, "_cached_mp"):
        if request.method == "POST":
            request._cached_mp = (request.POST, request.FILES)
        else:
            from io import BytesIO
            from django.http.multipartparser import MultiPartParser

            parser = MultiPartParser(request.META, BytesIO(request.body), request.upload_handlers)
            request._cached_mp = parser.parse()
    return request._cached_mp


def get_multipart_data_and_files(request):
    content_type = (request.META.get("CONTENT_TYPE") or "").lower()
    if "multipart/form-data" in content_type:
        return _parse_multipart_if_needed(request)
    from su_portal.middleware import parse_json_body

    return parse_json_body(request), {}
