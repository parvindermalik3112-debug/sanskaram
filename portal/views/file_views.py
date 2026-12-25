"""Secure file serving with HTTP Range (206) support for large PDFs + Pillow image upload."""

import re
from django.conf import settings
from django.db.models import F
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from portal.auth_utils import optional_auth, require_auth
from portal.helpers import get_multipart_data_and_files, log_audit
from portal.models import Document, ManagedFile
from portal.upload_utils import ALLOWED_FOLDERS, save_uploaded_file
from su_portal.middleware import get_client_ip

RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


def _file_iterator(file_path, start=0, length=None, chunk_size=65536):
    with open(file_path, "rb") as f:
        f.seek(start)
        remaining = length
        while True:
            to_read = chunk_size if remaining is None else min(chunk_size, remaining)
            if to_read <= 0:
                break
            data = f.read(to_read)
            if not data:
                break
            if remaining is not None:
                remaining -= len(data)
            yield data


@require_auth
def files_list_view(request):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    folder = request.GET.get("folder", "")
    qs = ManagedFile.objects.all()
    if folder in ALLOWED_FOLDERS:
        qs = qs.filter(storage_folder=folder)
    rows = qs.order_by("-created_at")[:200]
    items = [
        {
            "id": r.id,
            "original_name": r.original_name,
            "storage_folder": r.storage_folder,
            "mime_type": r.mime_type,
            "extension": r.extension,
            "size_bytes": r.size_bytes,
            "is_public": r.is_public,
            "created_at": r.created_at,
            "view_url": f"/api/files/{r.id}",
            "download_url": f"/api/files/{r.id}?download=1",
        }
        for r in rows
    ]
    return JsonResponse({"items": items})


@require_auth
def upload_image_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    data, files = get_multipart_data_and_files(request)
    img_file = files.get("file") or files.get("image")
    if not img_file:
        return JsonResponse({"error": "Please select an image file to upload."}, status=400)
    folder = data.get("folder") if data.get("folder") in ("site", "people", "general") else "site"
    stored = save_uploaded_file(img_file, folder, request.portal_user.id, mode="image", is_public=1)
    log_audit(
        request.portal_user.id,
        "image_uploaded",
        "file",
        stored["id"],
        {"folder": folder, "name": stored["original_name"]},
        get_client_ip(request),
    )
    return JsonResponse({"file": stored, "message": "Image uploaded successfully."}, status=201)


@optional_auth
def serve_file_view(request, file_id: int):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed."}, status=405)

    file_row = ManagedFile.objects.filter(id=file_id).first()
    if not file_row:
        return JsonResponse({"error": "File not found."}, status=404)

    if not file_row.is_public and not request.portal_user:
        return JsonResponse({"error": "You are not authorized to access this file."}, status=403)

    file_path = (settings.UPLOAD_DIR / file_row.storage_folder / file_row.stored_name).resolve()
    if not str(file_path).startswith(str(settings.UPLOAD_DIR.resolve()) + "/") or not file_path.is_file():
        return JsonResponse({"error": "Stored file could not be located on disk."}, status=404)

    file_size = file_path.stat().st_size
    is_download = request.GET.get("download") in ("1", "true")

    if is_download and request.GET.get("docId"):
        try:
            doc_id = int(request.GET.get("docId"))
            if doc_id > 0:
                Document.objects.filter(id=doc_id, file_id=file_id).update(
                    download_count=F("download_count") + 1
                )
        except (ValueError, TypeError):
            pass

    safe_name = file_row.original_name.replace("\r", "_").replace("\n", "_").replace('"', "_")
    inline_safe = file_row.mime_type == "application/pdf" or file_row.mime_type.startswith("image/")
    disposition = "attachment" if (is_download or not inline_safe) else "inline"

    range_header = request.META.get("HTTP_RANGE", "")
    if range_header and not is_download:
        match = RANGE_RE.match(range_header.strip())
        if match:
            start_s, end_s = match.groups()
            start = int(start_s) if start_s else 0
            end = int(end_s) if end_s else file_size - 1
            if start >= file_size or end >= file_size or start > end:
                resp = HttpResponse(status=416)
                resp["Content-Range"] = f"bytes */{file_size}"
                return resp
            length = end - start + 1
            resp = StreamingHttpResponse(
                _file_iterator(file_path, start=start, length=length),
                status=206,
                content_type=file_row.mime_type,
            )
            resp["Content-Range"] = f"bytes {start}-{end}/{file_size}"
            resp["Content-Length"] = str(length)
        else:
            resp = StreamingHttpResponse(
                _file_iterator(file_path), status=200, content_type=file_row.mime_type
            )
            resp["Content-Length"] = str(file_size)
    else:
        resp = StreamingHttpResponse(
            _file_iterator(file_path), status=200, content_type=file_row.mime_type
        )
        resp["Content-Length"] = str(file_size)

    resp["Content-Disposition"] = f'{disposition}; filename="{safe_name}"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Accept-Ranges"] = "bytes"
    if file_row.extension == ".svg":
        resp["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
    if file_row.mime_type.startswith("image/") and not is_download:
        resp["Cache-Control"] = "public, max-age=86400"
    else:
        resp["Cache-Control"] = "private, max-age=300"
    return resp
