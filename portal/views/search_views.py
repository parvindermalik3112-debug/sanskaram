"""Global search & admin dashboard stats views."""

from django.conf import settings
from django.db.models import Q, Sum, TextField
from django.db.models.functions import Coalesce, Substr
from django.http import JsonResponse
from portal.auth_utils import require_auth
from portal.helpers import clean_str
from portal.models import (
    Assignment,
    AuditLog,
    Category,
    Committee,
    ContactMessage,
    Document,
    ManagedFile,
    NewsEvent,
    Person,
)


def global_search_view(request):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    q = clean_str(request.GET.get("q"), 120)
    if not q:
        return JsonResponse(
            {"query": "", "total": 0, "people": [], "documents": [], "assignments": [], "news": [], "committees": []}
        )

    people = [
        {
            "id": p.id,
            "full_name": p.full_name,
            "designation": p.designation,
            "department": p.department,
            "photo_file_id": p.photo_file_id,
            "category_name": p.category.name if p.category else "",
            "photo_url": f"/api/files/{p.photo_file_id}" if p.photo_file_id else "",
        }
        for p in Person.objects.select_related("category")
        .filter(is_published=1)
        .filter(
            Q(full_name__icontains=q)
            | Q(designation__icontains=q)
            | Q(department__icontains=q)
            | Q(specialization__icontains=q)
            | Q(bio__icontains=q)
        )
        .order_by("-is_featured_dean", "full_name")[:10]
    ]

    documents = [
        {
            "id": d.id,
            "title": d.title,
            "description": d.description,
            "folder_path": d.folder_path,
            "version": d.version,
            "file_id": d.file_id,
            "size_bytes": d.file.size_bytes,
            "category_name": d.category.name if d.category else "",
            "view_url": f"/api/files/{d.file_id}",
            "download_url": f"/api/files/{d.file_id}?download=1&docId={d.id}",
        }
        for d in Document.objects.select_related("file", "category")
        .filter(is_published=1)
        .filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(tags__icontains=q)
            | Q(folder_path__icontains=q)
            | Q(file__original_name__icontains=q)
        )
        .order_by("-created_at")[:10]
    ]

    assignments = [
        {
            "id": a.id,
            "title": a.title,
            "subject": a.subject,
            "semester": a.semester,
            "deadline": a.deadline or "",
            "material_type": a.material_type,
            "primary_file_id": a.primary_file_id,
            "view_url": f"/api/files/{a.primary_file_id}" if a.primary_file_id else "",
            "download_url": f"/api/files/{a.primary_file_id}?download=1" if a.primary_file_id else "",
        }
        for a in Assignment.objects.filter(is_published=1)
        .filter(
            Q(title__icontains=q)
            | Q(subject__icontains=q)
            | Q(course_code__icontains=q)
            | Q(semester__icontains=q)
            | Q(description__icontains=q)
        )
        .order_by("deadline", "-created_at")[:10]
    ]

    news = [
        {
            "id": n.id,
            "title": n.title,
            "summary": n.summary,
            "event_type": n.event_type,
            "event_date": n.event_date or "",
            "location": n.location,
        }
        for n in NewsEvent.objects.filter(is_published=1)
        .filter(Q(title__icontains=q) | Q(summary__icontains=q) | Q(content__icontains=q) | Q(location__icontains=q))
        .annotate(
            sort_date=Coalesce("event_date", Substr("created_at", 1, 10), output_field=TextField())
        )
        .order_by("-sort_date")[:10]
    ]

    committees = [
        {"id": c.id, "name": c.name, "description": c.description, "chairperson_name": c.chairperson_name}
        for c in Committee.objects.filter(is_published=1)
        .filter(
            Q(name__icontains=q)
            | Q(description__icontains=q)
            | Q(chairperson_name__icontains=q)
            | Q(members_text__icontains=q)
        )
        .order_by("display_order")[:10]
    ]

    return JsonResponse(
        {
            "query": q,
            "total": len(people) + len(documents) + len(assignments) + len(news) + len(committees),
            "people": people,
            "documents": documents,
            "assignments": assignments,
            "news": news,
            "committees": committees,
        }
    )


@require_auth
def dashboard_stats_view(request):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed."}, status=405)

    counts = {
        "people": Person.objects.count(),
        "documents": Document.objects.count(),
        "assignments": Assignment.objects.count(),
        "news": NewsEvent.objects.count(),
        "committees": Committee.objects.count(),
        "categories": Category.objects.count(),
        "unread_messages": ContactMessage.objects.filter(status="new").count(),
        "total_files": ManagedFile.objects.count(),
        "total_storage_bytes": ManagedFile.objects.aggregate(s=Sum("size_bytes"))["s"] or 0,
        "total_downloads": Document.objects.aggregate(s=Sum("download_count"))["s"] or 0,
    }

    recent_audit = [
        {
            "id": a.id,
            "action": a.action,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "details": a.details,
            "created_at": a.created_at,
            "user_name": a.user.name if a.user else None,
        }
        for a in AuditLog.objects.select_related("user").order_by("-created_at")[:15]
    ]

    return JsonResponse(
        {
            "counts": counts,
            "limits": {
                "max_pdf_size_mb": settings.MAX_PDF_SIZE_MB,
                "max_image_size_mb": settings.MAX_IMAGE_SIZE_MB,
                "max_files_per_upload": settings.MAX_FILES_PER_UPLOAD,
            },
            "recent_activity": recent_audit,
        }
    )
