"""Assignments & academic materials CRUD views with primary PDF + multiple attachments."""

import math
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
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
from portal.models import Assignment, AssignmentAttachment
from portal.upload_utils import save_uploaded_file
from su_portal.middleware import get_client_ip

MATERIAL_TYPES = {"assignment", "notes", "syllabus", "lab_manual", "question_paper", "other"}


def _serialize_attachments(assignment_id: int):
    rows = AssignmentAttachment.objects.select_related("file").filter(assignment_id=assignment_id).order_by("id")
    return [
        {
            "id": att.id,
            "label": att.label or att.file.original_name,
            "file_id": att.file_id,
            "original_name": att.file.original_name,
            "mime_type": att.file.mime_type,
            "extension": att.file.extension,
            "size_bytes": att.file.size_bytes,
            "view_url": f"/api/files/{att.file_id}",
            "download_url": f"/api/files/{att.file_id}?download=1",
        }
        for att in rows
    ]


def _serialize_assignment(a: Assignment):
    return {
        "id": a.id,
        "title": a.title,
        "subject": a.subject,
        "course_code": a.course_code,
        "semester": a.semester,
        "description": a.description,
        "instructions": a.instructions,
        "deadline": a.deadline or "",
        "max_marks": a.max_marks,
        "material_type": a.material_type,
        "category_id": a.category_id,
        "category_name": a.category.name if a.category else "",
        "primary_file_id": a.primary_file_id,
        "primary_file": format_file_meta(a.primary_file),
        "attachments": _serialize_attachments(a.id),
        "is_published": bool(a.is_published),
        "created_at": a.created_at,
        "updated_at": a.updated_at,
    }


@optional_auth
def assignments_list_create_view(request):
    if request.method == "GET":
        page, limit, offset = parse_pagination(request.GET, 12, 100)
        search = clean_str(request.GET.get("search"), 120)
        cat_id = clean_nullable_int(request.GET.get("category_id"))
        subject = clean_str(request.GET.get("subject"), 120)
        semester = clean_str(request.GET.get("semester"), 60)
        mat_type = clean_str(request.GET.get("material_type"), 40)
        include_unpub = bool(request.portal_user and request.GET.get("includeUnpublished") == "1")

        qs = Assignment.objects.select_related("category", "primary_file")
        if not include_unpub:
            qs = qs.filter(is_published=1)
        if cat_id:
            qs = qs.filter(category_id=cat_id)
        if subject:
            qs = qs.filter(subject__iexact=subject)
        if semester:
            qs = qs.filter(semester__iexact=semester)
        if mat_type in MATERIAL_TYPES:
            qs = qs.filter(material_type=mat_type)
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(subject__icontains=search)
                | Q(course_code__icontains=search)
                | Q(description__icontains=search)
                | Q(semester__icontains=search)
            )

        total = qs.count()
        qs = qs.annotate(
            has_no_deadline=Case(
                When(Q(deadline__isnull=True) | Q(deadline=""), then=Value(1)),
                default=Value(0),
                output_field=IntegerField(),
            )
        ).order_by("has_no_deadline", "deadline", "-created_at")
        rows = qs[offset : offset + limit]

        base_qs = Assignment.objects.all() if include_unpub else Assignment.objects.filter(is_published=1)
        subjects = sorted(set(base_qs.exclude(subject="").values_list("subject", flat=True)), key=str.lower)
        semesters = sorted(set(base_qs.exclude(semester="").values_list("semester", flat=True)), key=str.lower)

        return JsonResponse(
            {
                "items": [_serialize_assignment(a) for a in rows],
                "subjects": subjects,
                "semesters": semesters,
                "pagination": {
                    "page": page,
                    "limit": limit,
                    "total": total,
                    "totalPages": max(1, math.ceil(total / limit)),
                },
            }
        )

    if request.method == "POST":
        return _create_assignment(request)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _create_assignment(request):
    data, files = get_multipart_data_and_files(request)
    title = clean_str(data.get("title"), 200)
    if not title:
        return JsonResponse({"error": "Assignment title is required."}, status=400)

    deadline = clean_str(data.get("deadline"), 30)
    if not is_safe_date(deadline):
        return JsonResponse({"error": "Deadline must be in YYYY-MM-DD format."}, status=400)

    mat_type = data.get("material_type") if data.get("material_type") in MATERIAL_TYPES else "assignment"
    created_file_ids = []

    try:
        primary_file_id = None
        primary_f = files.get("primary_file") if files else None
        if primary_f:
            sf = save_uploaded_file(primary_f, "assignments", request.portal_user.id, mode="doc")
            primary_file_id = sf["id"]
            created_file_ids.append(sf["id"])

        stored_atts = []
        att_list = files.getlist("attachments") if hasattr(files, "getlist") else []
        for f in att_list:
            sf = save_uploaded_file(f, "assignments", request.portal_user.id, mode="doc")
            stored_atts.append(sf)
            created_file_ids.append(sf["id"])

        now = utc_now_str()
        with transaction.atomic():
            a = Assignment.objects.create(
                title=title,
                subject=clean_str(data.get("subject"), 160),
                course_code=clean_str(data.get("course_code"), 40),
                semester=clean_str(data.get("semester"), 60),
                description=clean_str(data.get("description"), 4000),
                instructions=clean_str(data.get("instructions"), 4000),
                deadline=deadline or None,
                max_marks=clean_str(data.get("max_marks"), 40),
                material_type=mat_type,
                category_id=clean_nullable_int(data.get("category_id")),
                primary_file_id=primary_file_id,
                is_published=clean_bool_int(data.get("is_published"), 1),
                created_by_id=request.portal_user.id,
                created_at=now,
                updated_at=now,
            )
            for att in stored_atts:
                AssignmentAttachment.objects.create(
                    assignment_id=a.id,
                    file_id=att["id"],
                    label=att["original_name"],
                    created_at=now,
                )

        item = _serialize_assignment(
            Assignment.objects.select_related("category", "primary_file").get(id=a.id)
        )
        log_audit(
            request.portal_user.id,
            "assignment_created",
            "assignment",
            a.id,
            {"title": title, "material_type": mat_type},
            get_client_ip(request),
        )
        return JsonResponse({"item": item, "message": f'"{title}" created successfully.'}, status=201)
    except Exception:
        for fid in created_file_ids:
            delete_file_if_unreferenced(fid)
        raise


@optional_auth
def assignment_detail_view(request, assignment_id: int):
    existing = Assignment.objects.select_related("category", "primary_file").filter(id=assignment_id).first()
    if not existing or (request.method == "GET" and not existing.is_published and not request.portal_user):
        return JsonResponse({"error": "Assignment not found."}, status=404)

    if request.method == "GET":
        return JsonResponse({"item": _serialize_assignment(existing)})

    if request.method == "PUT":
        return _update_assignment(request, existing)

    if request.method == "DELETE":
        return _delete_assignment(request, existing)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _update_assignment(request, existing: Assignment):
    data, files = get_multipart_data_and_files(request)
    title = clean_str(data.get("title", existing.title), 200)
    if not title:
        return JsonResponse({"error": "Assignment title is required."}, status=400)

    deadline = clean_str(data.get("deadline"), 30) if "deadline" in data else (existing.deadline or "")
    if not is_safe_date(deadline):
        return JsonResponse({"error": "Deadline must be in YYYY-MM-DD format."}, status=400)

    mat_type = (
        data.get("material_type")
        if data.get("material_type") in MATERIAL_TYPES
        else existing.material_type
    )

    old_primary_id = existing.primary_file_id
    primary_file_id = old_primary_id
    created_file_ids = []

    try:
        primary_f = files.get("primary_file") if files else None
        if primary_f:
            sf = save_uploaded_file(primary_f, "assignments", request.portal_user.id, mode="doc")
            primary_file_id = sf["id"]
            created_file_ids.append(sf["id"])
        elif clean_bool_int(data.get("remove_primary_file"), 0) == 1:
            primary_file_id = None

        stored_atts = []
        att_list = files.getlist("attachments") if hasattr(files, "getlist") else []
        for f in att_list:
            sf = save_uploaded_file(f, "assignments", request.portal_user.id, mode="doc")
            stored_atts.append(sf)
            created_file_ids.append(sf["id"])

        now = utc_now_str()
        with transaction.atomic():
            existing.title = title
            if "subject" in data:
                existing.subject = clean_str(data.get("subject"), 160)
            if "course_code" in data:
                existing.course_code = clean_str(data.get("course_code"), 40)
            if "semester" in data:
                existing.semester = clean_str(data.get("semester"), 60)
            if "description" in data:
                existing.description = clean_str(data.get("description"), 4000)
            if "instructions" in data:
                existing.instructions = clean_str(data.get("instructions"), 4000)
            existing.deadline = deadline or None
            if "max_marks" in data:
                existing.max_marks = clean_str(data.get("max_marks"), 40)
            existing.material_type = mat_type
            if "category_id" in data:
                existing.category_id = clean_nullable_int(data.get("category_id"))
            existing.primary_file_id = primary_file_id
            if "is_published" in data:
                existing.is_published = clean_bool_int(data.get("is_published"))
            existing.updated_at = now
            existing.save()

            for att in stored_atts:
                AssignmentAttachment.objects.create(
                    assignment_id=existing.id,
                    file_id=att["id"],
                    label=att["original_name"],
                    created_at=now,
                )

        if old_primary_id and old_primary_id != primary_file_id:
            delete_file_if_unreferenced(old_primary_id)

        item = _serialize_assignment(
            Assignment.objects.select_related("category", "primary_file").get(id=existing.id)
        )
        log_audit(
            request.portal_user.id,
            "assignment_updated",
            "assignment",
            existing.id,
            {"title": title},
            get_client_ip(request),
        )
        return JsonResponse({"item": item, "message": f'"{title}" updated successfully.'})
    except Exception:
        for fid in created_file_ids:
            delete_file_if_unreferenced(fid)
        raise


@require_auth
def assignment_attachment_delete_view(request, assignment_id: int, attachment_id: int):
    if request.method != "DELETE":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    att = AssignmentAttachment.objects.filter(id=attachment_id, assignment_id=assignment_id).first()
    if not att:
        return JsonResponse({"error": "Attachment not found."}, status=404)
    fid = att.file_id
    att.delete()
    delete_file_if_unreferenced(fid)
    return JsonResponse({"message": "Attachment removed successfully."})


@require_auth
def _delete_assignment(request, existing: Assignment):
    aid, title = existing.id, existing.title
    att_fids = list(
        AssignmentAttachment.objects.filter(assignment_id=aid).values_list("file_id", flat=True)
    )
    to_clean = list({f for f in [existing.primary_file_id, *att_fids] if f})

    with transaction.atomic():
        AssignmentAttachment.objects.filter(assignment_id=aid).delete()
        existing.delete()

    for fid in to_clean:
        delete_file_if_unreferenced(fid)

    log_audit(
        request.portal_user.id,
        "assignment_deleted",
        "assignment",
        aid,
        {"title": title},
        get_client_ip(request),
    )
    return JsonResponse({"message": f'"{title}" deleted successfully.'})
