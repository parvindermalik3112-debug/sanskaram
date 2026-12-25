"""Documents & PDFs library views (multi-PDF upload, version history, replace, search/filter)."""

import math
import re
from django.db import transaction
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
    log_audit,
    parse_pagination,
    utc_now_str,
)
from portal.models import Document, DocumentVersion
from portal.upload_utils import save_uploaded_file
from su_portal.middleware import get_client_ip


def _serialize_document(d: Document):
    return {
        "id": d.id,
        "title": d.title,
        "description": d.description,
        "category_id": d.category_id,
        "category_name": d.category.name if d.category else "",
        "folder_path": d.folder_path,
        "version": d.version,
        "tags": d.tags,
        "academic_year": d.academic_year,
        "download_count": d.download_count,
        "is_published": bool(d.is_published),
        "file_id": d.file_id,
        "file": format_file_meta(d.file),
        "view_url": f"/api/files/{d.file_id}",
        "download_url": f"/api/files/{d.file_id}?download=1&docId={d.id}",
        "created_at": d.created_at,
        "updated_at": d.updated_at,
    }


@optional_auth
def documents_list_create_view(request):
    if request.method == "GET":
        page, limit, offset = parse_pagination(request.GET, 12, 100)
        search = clean_str(request.GET.get("search"), 120)
        cat_id = clean_nullable_int(request.GET.get("category_id"))
        folder = clean_str(request.GET.get("folder"), 120)
        include_unpub = bool(request.portal_user and request.GET.get("includeUnpublished") == "1")

        qs = Document.objects.select_related("category", "file")
        if not include_unpub:
            qs = qs.filter(is_published=1)
        if cat_id:
            qs = qs.filter(category_id=cat_id)
        if folder:
            qs = qs.filter(folder_path__iexact=folder)
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(tags__icontains=search)
                | Q(folder_path__icontains=search)
                | Q(file__original_name__icontains=search)
            )

        total = qs.count()
        rows = qs.order_by("-created_at", "-id")[offset : offset + limit]

        folder_qs = Document.objects.exclude(folder_path="")
        if not include_unpub:
            folder_qs = folder_qs.filter(is_published=1)
        folders = sorted(set(folder_qs.values_list("folder_path", flat=True)), key=str.lower)

        return JsonResponse(
            {
                "items": [_serialize_document(d) for d in rows],
                "folders": folders,
                "pagination": {
                    "page": page,
                    "limit": limit,
                    "total": total,
                    "totalPages": max(1, math.ceil(total / limit)),
                },
            }
        )

    if request.method == "POST":
        return _upload_documents(request)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _upload_documents(request):
    from django.conf import settings

    data, files = get_multipart_data_and_files(request)
    uploaded_files = files.getlist("files") if hasattr(files, "getlist") else []
    if not uploaded_files and files.get("file"):
        uploaded_files = [files.get("file")]
    if not uploaded_files:
        return JsonResponse(
            {"error": "Please select at least one valid PDF file to upload."}, status=400
        )
    if len(uploaded_files) > settings.MAX_FILES_PER_UPLOAD:
        return JsonResponse(
            {"error": f"Too many files. Maximum allowed per upload is {settings.MAX_FILES_PER_UPLOAD}."},
            status=400,
        )

    custom_title = clean_str(data.get("title"), 200)
    description = clean_str(data.get("description"), 3000)
    cat_id = clean_nullable_int(data.get("category_id"))
    folder_path = clean_str(data.get("folder_path"), 160).strip("/")
    version = clean_str(data.get("version"), 40) or "1.0"
    tags = clean_str(data.get("tags"), 300)
    academic_year = clean_str(data.get("academic_year"), 40)
    is_published = clean_bool_int(data.get("is_published"), 1)

    created_file_ids = []
    try:
        stored_files = []
        for f in uploaded_files:
            sf = save_uploaded_file(f, "pdfs", request.portal_user.id, mode="pdf")
            stored_files.append(sf)
            created_file_ids.append(sf["id"])

        now = utc_now_str()
        created_ids = []
        with transaction.atomic():
            for idx, sf in enumerate(stored_files):
                derived = re.sub(r"[_-]+", " ", re.sub(r"\.pdf$", "", sf["original_name"], flags=re.I)).strip()
                if len(stored_files) == 1 and custom_title:
                    doc_title = custom_title
                elif custom_title:
                    doc_title = f"{custom_title} ({idx + 1})"
                else:
                    doc_title = derived or f"Document {idx + 1}"

                doc = Document.objects.create(
                    title=doc_title,
                    description=description,
                    category_id=cat_id,
                    folder_path=folder_path,
                    file_id=sf["id"],
                    version=version,
                    tags=tags,
                    academic_year=academic_year,
                    download_count=0,
                    is_published=is_published,
                    uploaded_by_id=request.portal_user.id,
                    created_at=now,
                    updated_at=now,
                )
                DocumentVersion.objects.create(
                    document_id=doc.id,
                    file_id=sf["id"],
                    version_label=version,
                    change_note="Initial upload",
                    uploaded_by_id=request.portal_user.id,
                    created_at=now,
                )
                created_ids.append(doc.id)

        items = [
            _serialize_document(Document.objects.select_related("category", "file").get(id=did))
            for did in created_ids
        ]
        log_audit(
            request.portal_user.id,
            "document_uploaded",
            "document",
            created_ids[0],
            {"count": len(created_ids), "titles": [i["title"] for i in items]},
            get_client_ip(request),
        )
        msg = (
            f'"{items[0]["title"]}" uploaded successfully.'
            if len(items) == 1
            else f"{len(items)} PDFs uploaded successfully."
        )
        return JsonResponse({"items": items, "item": items[0], "message": msg}, status=201)
    except Exception:
        for fid in created_file_ids:
            delete_file_if_unreferenced(fid)
        raise


@optional_auth
def document_detail_view(request, doc_id: int):
    existing = Document.objects.select_related("category", "file").filter(id=doc_id).first()
    if not existing or (request.method == "GET" and not existing.is_published and not request.portal_user):
        return JsonResponse({"error": "Document not found."}, status=404)

    if request.method == "GET":
        versions = [
            {
                "id": v.id,
                "version_label": v.version_label,
                "change_note": v.change_note,
                "created_at": v.created_at,
                "file_id": v.file_id,
                "original_name": v.file.original_name,
                "size_bytes": v.file.size_bytes,
                "mime_type": v.file.mime_type,
                "view_url": f"/api/files/{v.file_id}",
                "download_url": f"/api/files/{v.file_id}?download=1",
            }
            for v in DocumentVersion.objects.select_related("file")
            .filter(document_id=doc_id)
            .order_by("-created_at", "-id")
        ]
        payload = _serialize_document(existing)
        payload["versions"] = versions
        return JsonResponse({"item": payload})

    if request.method == "PUT":
        return _update_document(request, existing)

    if request.method == "DELETE":
        return _delete_document(request, existing)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _update_document(request, existing: Document):
    data, files = get_multipart_data_and_files(request)
    title = clean_str(data.get("title", existing.title), 200)
    if not title:
        return JsonResponse({"error": "Document title is required."}, status=400)

    new_file_id = None
    file_id = existing.file_id
    version = clean_str(data.get("version"), 40) or existing.version if "version" in data else existing.version
    change_note = clean_str(data.get("change_note"), 300) or "Replaced PDF file"

    try:
        replacement = files.get("file") if files else None
        if replacement:
            stored = save_uploaded_file(replacement, "pdfs", request.portal_user.id, mode="pdf")
            new_file_id = stored["id"]
            file_id = new_file_id
            if "version" not in data or data.get("version") == existing.version:
                try:
                    num = float(existing.version)
                    version = f"{num + 0.1:.1f}"
                except ValueError:
                    version = f"{existing.version}-rev"

        now = utc_now_str()
        with transaction.atomic():
            existing.title = title
            if "description" in data:
                existing.description = clean_str(data.get("description"), 3000)
            if "category_id" in data:
                existing.category_id = clean_nullable_int(data.get("category_id"))
            if "folder_path" in data:
                existing.folder_path = clean_str(data.get("folder_path"), 160).strip("/")
            existing.file_id = file_id
            existing.version = version
            if "tags" in data:
                existing.tags = clean_str(data.get("tags"), 300)
            if "academic_year" in data:
                existing.academic_year = clean_str(data.get("academic_year"), 40)
            if "is_published" in data:
                existing.is_published = clean_bool_int(data.get("is_published"))
            existing.updated_at = now
            existing.save()

            if new_file_id:
                DocumentVersion.objects.create(
                    document_id=existing.id,
                    file_id=new_file_id,
                    version_label=version,
                    change_note=change_note,
                    uploaded_by_id=request.portal_user.id,
                    created_at=now,
                )

        item = _serialize_document(
            Document.objects.select_related("category", "file").get(id=existing.id)
        )
        log_audit(
            request.portal_user.id,
            "document_replaced" if new_file_id else "document_updated",
            "document",
            existing.id,
            {"title": title, "version": version},
            get_client_ip(request),
        )
        msg = (
            f'"{title}" replaced with version {version}.'
            if new_file_id
            else f'"{title}" updated successfully.'
        )
        return JsonResponse({"item": item, "message": msg})
    except Exception:
        if new_file_id:
            delete_file_if_unreferenced(new_file_id)
        raise


@require_auth
def _delete_document(request, existing: Document):
    doc_id, title = existing.id, existing.title
    version_file_ids = list(
        DocumentVersion.objects.filter(document_id=doc_id).values_list("file_id", flat=True)
    )
    to_clean = list({existing.file_id, *version_file_ids})

    with transaction.atomic():
        DocumentVersion.objects.filter(document_id=doc_id).delete()
        existing.delete()

    for fid in to_clean:
        delete_file_if_unreferenced(fid)

    log_audit(
        request.portal_user.id,
        "document_deleted",
        "document",
        doc_id,
        {"title": title},
        get_client_ip(request),
    )
    return JsonResponse({"message": f'"{title}" deleted successfully.'})
