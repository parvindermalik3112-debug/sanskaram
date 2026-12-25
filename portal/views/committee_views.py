"""Committees & student activities CRUD views."""

import math
from django.db.models import Q
from django.http import JsonResponse
from portal.auth_utils import optional_auth, require_auth
from portal.helpers import (
    clean_bool_int,
    clean_nullable_int,
    clean_str,
    delete_file_if_unreferenced,
    format_file_meta,
    get_multipart_data_and_files,
    is_valid_email,
    log_audit,
    parse_pagination,
    utc_now_str,
)
from portal.models import Committee
from portal.upload_utils import save_uploaded_file
from su_portal.middleware import get_client_ip


def _serialize_committee(c: Committee):
    return {
        "id": c.id,
        "name": c.name,
        "description": c.description,
        "chairperson_name": c.chairperson_name,
        "members_text": c.members_text,
        "meeting_schedule": c.meeting_schedule,
        "contact_email": c.contact_email,
        "category_id": c.category_id,
        "category_name": c.category.name if c.category else "",
        "document_file_id": c.document_file_id,
        "document": format_file_meta(c.document_file),
        "display_order": c.display_order,
        "is_published": bool(c.is_published),
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


@optional_auth
def committees_list_create_view(request):
    if request.method == "GET":
        page, limit, offset = parse_pagination(request.GET, 12, 100)
        search = clean_str(request.GET.get("search"), 120)
        include_unpub = bool(request.portal_user and request.GET.get("includeUnpublished") == "1")

        qs = Committee.objects.select_related("category", "document_file")
        if not include_unpub:
            qs = qs.filter(is_published=1)
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(description__icontains=search)
                | Q(chairperson_name__icontains=search)
                | Q(members_text__icontains=search)
            )
        total = qs.count()
        rows = qs.order_by("display_order", "name")[offset : offset + limit]
        return JsonResponse(
            {
                "items": [_serialize_committee(c) for c in rows],
                "pagination": {
                    "page": page,
                    "limit": limit,
                    "total": total,
                    "totalPages": max(1, math.ceil(total / limit)),
                },
            }
        )

    if request.method == "POST":
        return _create_committee(request)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _create_committee(request):
    data, files = get_multipart_data_and_files(request)
    name = clean_str(data.get("name"), 160)
    if not name:
        return JsonResponse({"error": "Committee name is required."}, status=400)
    email = clean_str(data.get("contact_email"), 200)
    if email and not is_valid_email(email):
        return JsonResponse({"error": "Invalid contact email."}, status=400)

    doc_id = None
    try:
        if files and files.get("document"):
            sf = save_uploaded_file(files["document"], "pdfs", request.portal_user.id, mode="doc")
            doc_id = sf["id"]
        try:
            display_order = int(data.get("display_order") or 0)
        except (ValueError, TypeError):
            display_order = 0
        now = utc_now_str()
        c = Committee.objects.create(
            name=name,
            description=clean_str(data.get("description"), 4000),
            chairperson_name=clean_str(data.get("chairperson_name"), 160),
            members_text=clean_str(data.get("members_text"), 4000),
            meeting_schedule=clean_str(data.get("meeting_schedule"), 300),
            contact_email=email,
            category_id=clean_nullable_int(data.get("category_id")),
            document_file_id=doc_id,
            display_order=display_order,
            is_published=clean_bool_int(data.get("is_published"), 1),
            created_by_id=request.portal_user.id,
            created_at=now,
            updated_at=now,
        )
        c = Committee.objects.select_related("category", "document_file").get(id=c.id)
        log_audit(
            request.portal_user.id,
            "committee_created",
            "committee",
            c.id,
            {"name": name},
            get_client_ip(request),
        )
        return JsonResponse(
            {"item": _serialize_committee(c), "message": f'"{name}" created successfully.'}, status=201
        )
    except Exception:
        if doc_id:
            delete_file_if_unreferenced(doc_id)
        raise


@require_auth
def committee_detail_view(request, comm_id: int):
    existing = Committee.objects.select_related("category", "document_file").filter(id=comm_id).first()
    if not existing:
        return JsonResponse({"error": "Committee not found."}, status=404)

    if request.method == "PUT":
        data, files = get_multipart_data_and_files(request)
        name = clean_str(data.get("name", existing.name), 160)
        if not name:
            return JsonResponse({"error": "Committee name is required."}, status=400)
        email = clean_str(data.get("contact_email"), 200) if "contact_email" in data else existing.contact_email
        if email and not is_valid_email(email):
            return JsonResponse({"error": "Invalid contact email."}, status=400)

        old_doc = existing.document_file_id
        doc_id = old_doc
        new_doc = None
        try:
            if files and files.get("document"):
                sf = save_uploaded_file(files["document"], "pdfs", request.portal_user.id, mode="doc")
                new_doc = sf["id"]
                doc_id = new_doc
            elif clean_bool_int(data.get("remove_document"), 0) == 1:
                doc_id = None

            existing.name = name
            if "description" in data:
                existing.description = clean_str(data.get("description"), 4000)
            if "chairperson_name" in data:
                existing.chairperson_name = clean_str(data.get("chairperson_name"), 160)
            if "members_text" in data:
                existing.members_text = clean_str(data.get("members_text"), 4000)
            if "meeting_schedule" in data:
                existing.meeting_schedule = clean_str(data.get("meeting_schedule"), 300)
            existing.contact_email = email
            if "category_id" in data:
                existing.category_id = clean_nullable_int(data.get("category_id"))
            existing.document_file_id = doc_id
            if "display_order" in data:
                try:
                    existing.display_order = int(data.get("display_order") or 0)
                except (ValueError, TypeError):
                    pass
            if "is_published" in data:
                existing.is_published = clean_bool_int(data.get("is_published"))
            existing.updated_at = utc_now_str()
            existing.save()

            if old_doc and old_doc != doc_id:
                delete_file_if_unreferenced(old_doc)

            c = Committee.objects.select_related("category", "document_file").get(id=existing.id)
            return JsonResponse({"item": _serialize_committee(c), "message": f'"{name}" updated successfully.'})
        except Exception:
            if new_doc:
                delete_file_if_unreferenced(new_doc)
            raise

    if request.method == "DELETE":
        cid, name, doc_id = existing.id, existing.name, existing.document_file_id
        existing.delete()
        if doc_id:
            delete_file_if_unreferenced(doc_id)
        log_audit(
            request.portal_user.id,
            "committee_deleted",
            "committee",
            cid,
            {"name": name},
            get_client_ip(request),
        )
        return JsonResponse({"message": f'"{name}" deleted successfully.'})

    return JsonResponse({"error": "Method not allowed."}, status=405)
