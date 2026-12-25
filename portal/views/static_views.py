"""Static frontend asset serving (strict allowlist) + health & public summary APIs."""

import mimetypes
from datetime import datetime, timezone
from pathlib import Path
from django.conf import settings
from django.db import connection
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from portal.models import Assignment, Committee, Document, NewsEvent, Person


def health_view(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse(
            {
                "status": "ok",
                "backend": "django",
                "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "limits": {
                    "max_pdf_size_mb": settings.MAX_PDF_SIZE_MB,
                    "max_image_size_mb": settings.MAX_IMAGE_SIZE_MB,
                    "max_files_per_upload": settings.MAX_FILES_PER_UPLOAD,
                },
            }
        )
    except Exception as exc:
        return JsonResponse({"status": "error", "error": str(exc)}, status=500)


def public_summary_view(_request):
    return JsonResponse(
        {
            "people_count": Person.objects.filter(is_published=1).count(),
            "documents_count": Document.objects.filter(is_published=1).count(),
            "assignments_count": Assignment.objects.filter(is_published=1).count(),
            "news_count": NewsEvent.objects.filter(is_published=1).count(),
            "committees_count": Committee.objects.filter(is_published=1).count(),
        }
    )


def _serve_file(path: Path, cache_max_age=0):
    if not path.is_file():
        raise Http404("Not found")
    ctype, _ = mimetypes.guess_type(str(path))
    resp = FileResponse(open(path, "rb"), content_type=ctype or "application/octet-stream")
    if cache_max_age > 0:
        resp["Cache-Control"] = f"public, max-age={cache_max_age}"
    return resp


def home_html_view(_request):
    return _serve_file(settings.BASE_DIR / "home.html")


def home_css_view(_request):
    return _serve_file(settings.BASE_DIR / "homestyl.css")


def home_js_view(_request):
    return _serve_file(settings.BASE_DIR / "homes.js")


def images_static_view(_request, filename: str):
    base = (settings.BASE_DIR / "images").resolve()
    target = (base / filename).resolve()
    if not str(target).startswith(str(base) + "/"):
        return HttpResponse(status=404)
    return _serve_file(target, cache_max_age=86400)


def admin_index_view(_request):
    return _serve_file(settings.BASE_DIR / "admin" / "index.html")


def admin_static_view(_request, filename: str):
    base = (settings.BASE_DIR / "admin").resolve()
    target = (base / filename).resolve()
    if not str(target).startswith(str(base) + "/") or not target.is_file():
        return HttpResponse(status=404)
    return _serve_file(target)


def api_not_found_view(_request, _path=""):
    return JsonResponse({"error": "API endpoint not found."}, status=404)
