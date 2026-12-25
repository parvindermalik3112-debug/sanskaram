"""News, announcements & events CRUD views (with Pillow cover image & PDF attachments)."""

import math
from django.db.models import F, Q, TextField
from django.db.models.functions import Coalesce, Substr
from django.http import JsonResponse
from portal.auth_utils import optional_auth, require_auth
from portal.helpers import (
    clean_bool_int,
    clean_nullable_int,
    clean_str,
    delete_file_if_unreferenced,
    format_file_meta,
    get_multipart_data_and_files,
    is_safe_date,
    log_audit,
    parse_pagination,
    utc_now_str,
)
from portal.models import NewsEvent
from portal.upload_utils import save_uploaded_file
from su_portal.middleware import get_client_ip

EVENT_TYPES = {"news", "event", "workshop", "announcement"}


def _serialize_news(n: NewsEvent):
    img = format_file_meta(n.image_file)
    return {
        "id": n.id,
        "title": n.title,
        "summary": n.summary,
        "content": n.content,
        "event_type": n.event_type,
        "event_date": n.event_date or "",
        "location": n.location,
        "category_id": n.category_id,
        "category_name": n.category.name if n.category else "",
        "image_file_id": n.image_file_id,
        "image_url": img["view_url"] if img else "",
        "image": img,
        "attachment_file_id": n.attachment_file_id,
        "attachment": format_file_meta(n.attachment_file),
        "is_featured": bool(n.is_featured),
        "is_published": bool(n.is_published),
        "created_at": n.created_at,
        "updated_at": n.updated_at,
    }


@optional_auth
def news_list_create_view(request):
    if request.method == "GET":
        page, limit, offset = parse_pagination(request.GET, 10, 100)
        search = clean_str(request.GET.get("search"), 120)
        ev_type = clean_str(request.GET.get("event_type"), 30)
        cat_id = clean_nullable_int(request.GET.get("category_id"))
        include_unpub = bool(request.portal_user and request.GET.get("includeUnpublished") == "1")

        qs = NewsEvent.objects.select_related("category", "image_file", "attachment_file")
        if not include_unpub:
            qs = qs.filter(is_published=1)
        if ev_type in EVENT_TYPES:
            qs = qs.filter(event_type=ev_type)
        if cat_id:
            qs = qs.filter(category_id=cat_id)
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(summary__icontains=search)
                | Q(content__icontains=search)
                | Q(location__icontains=search)
            )

        total = qs.count()
        rows = qs.annotate(
            sort_date=Coalesce("event_date", Substr("created_at", 1, 10), output_field=TextField())
        ).order_by(
            "-is_featured", "-sort_date", "-id"
        )[offset : offset + limit]

        return JsonResponse(
            {
                "items": [_serialize_news(n) for n in rows],
                "pagination": {
                    "page": page,
                    "limit": limit,
                    "total": total,
                    "totalPages": max(1, math.ceil(total / limit)),
                },
            }
        )

    if request.method == "POST":
        return _create_news(request)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _create_news(request):
    data, files = get_multipart_data_and_files(request)
    title = clean_str(data.get("title"), 200)
    if not title:
        return JsonResponse({"error": "Title is required."}, status=400)
    ev_date = clean_str(data.get("event_date"), 30)
    if not is_safe_date(ev_date):
        return JsonResponse({"error": "Event date must be YYYY-MM-DD."}, status=400)
    ev_type = data.get("event_type") if data.get("event_type") in EVENT_TYPES else "announcement"

    created = []
    try:
        image_file_id = None
        if files and files.get("image"):
            sf = save_uploaded_file(files["image"], "general", request.portal_user.id, mode="image")
            image_file_id = sf["id"]
            created.append(image_file_id)

        att_file_id = None
        if files and files.get("attachment"):
            sf = save_uploaded_file(files["attachment"], "pdfs", request.portal_user.id, mode="doc")
            att_file_id = sf["id"]
            created.append(att_file_id)

        now = utc_now_str()
        n = NewsEvent.objects.create(
            title=title,
            summary=clean_str(data.get("summary"), 600),
            content=clean_str(data.get("content"), 8000),
            event_type=ev_type,
            event_date=ev_date or None,
            location=clean_str(data.get("location"), 200),
            category_id=clean_nullable_int(data.get("category_id")),
            image_file_id=image_file_id,
            attachment_file_id=att_file_id,
            is_featured=clean_bool_int(data.get("is_featured"), 0),
            is_published=clean_bool_int(data.get("is_published"), 1),
            created_by_id=request.portal_user.id,
            created_at=now,
            updated_at=now,
        )
        n = NewsEvent.objects.select_related("category", "image_file", "attachment_file").get(id=n.id)
        log_audit(
            request.portal_user.id,
            "news_created",
            "news_event",
            n.id,
            {"title": title, "event_type": ev_type},
            get_client_ip(request),
        )
        return JsonResponse({"item": _serialize_news(n), "message": f'"{title}" published successfully.'}, status=201)
    except Exception:
        for fid in created:
            delete_file_if_unreferenced(fid)
        raise


@require_auth
def news_detail_view(request, news_id: int):
    existing = NewsEvent.objects.select_related("category", "image_file", "attachment_file").filter(id=news_id).first()
    if not existing:
        return JsonResponse({"error": "News/event item not found."}, status=404)

    if request.method == "PUT":
        data, files = get_multipart_data_and_files(request)
        title = clean_str(data.get("title", existing.title), 200)
        if not title:
            return JsonResponse({"error": "Title is required."}, status=400)
        ev_date = clean_str(data.get("event_date"), 30) if "event_date" in data else (existing.event_date or "")
        if not is_safe_date(ev_date):
            return JsonResponse({"error": "Event date must be YYYY-MM-DD."}, status=400)
        ev_type = data.get("event_type") if data.get("event_type") in EVENT_TYPES else existing.event_type

        old_img, old_att = existing.image_file_id, existing.attachment_file_id
        img_id, att_id = old_img, old_att
        created = []
        try:
            if files and files.get("image"):
                sf = save_uploaded_file(files["image"], "general", request.portal_user.id, mode="image")
                img_id = sf["id"]
                created.append(img_id)
            elif clean_bool_int(data.get("remove_image"), 0) == 1:
                img_id = None

            if files and files.get("attachment"):
                sf = save_uploaded_file(files["attachment"], "pdfs", request.portal_user.id, mode="doc")
                att_id = sf["id"]
                created.append(att_id)
            elif clean_bool_int(data.get("remove_attachment"), 0) == 1:
                att_id = None

            existing.title = title
            if "summary" in data:
                existing.summary = clean_str(data.get("summary"), 600)
            if "content" in data:
                existing.content = clean_str(data.get("content"), 8000)
            existing.event_type = ev_type
            existing.event_date = ev_date or None
            if "location" in data:
                existing.location = clean_str(data.get("location"), 200)
            if "category_id" in data:
                existing.category_id = clean_nullable_int(data.get("category_id"))
            existing.image_file_id = img_id
            existing.attachment_file_id = att_id
            if "is_featured" in data:
                existing.is_featured = clean_bool_int(data.get("is_featured"))
            if "is_published" in data:
                existing.is_published = clean_bool_int(data.get("is_published"))
            existing.updated_at = utc_now_str()
            existing.save()

            if old_img and old_img != img_id:
                delete_file_if_unreferenced(old_img)
            if old_att and old_att != att_id:
                delete_file_if_unreferenced(old_att)

            n = NewsEvent.objects.select_related("category", "image_file", "attachment_file").get(id=existing.id)
            return JsonResponse({"item": _serialize_news(n), "message": f'"{title}" updated successfully.'})
        except Exception:
            for fid in created:
                delete_file_if_unreferenced(fid)
            raise

    if request.method == "DELETE":
        nid, title = existing.id, existing.title
        old_img, old_att = existing.image_file_id, existing.attachment_file_id
        existing.delete()
        if old_img:
            delete_file_if_unreferenced(old_img)
        if old_att:
            delete_file_if_unreferenced(old_att)
        log_audit(
            request.portal_user.id,
            "news_deleted",
            "news_event",
            nid,
            {"title": title},
            get_client_ip(request),
        )
        return JsonResponse({"message": f'"{title}" deleted successfully.'})

    return JsonResponse({"error": "Method not allowed."}, status=405)
