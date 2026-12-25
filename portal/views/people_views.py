"""People & Faculty directory CRUD views with Pillow photo upload & optimization."""

import math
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
    is_valid_email,
    is_valid_url,
    log_audit,
    parse_pagination,
    utc_now_str,
)
from portal.models import Person
from portal.upload_utils import save_uploaded_file
from su_portal.middleware import get_client_ip


def _serialize_person(p: Person):
    photo = format_file_meta(p.photo_file)
    return {
        "id": p.id,
        "full_name": p.full_name,
        "designation": p.designation,
        "department": p.department,
        "category_id": p.category_id,
        "category_name": p.category.name if p.category else "",
        "category_slug": p.category.slug if p.category else "",
        "bio": p.bio,
        "message": p.message,
        "email": p.email,
        "phone": p.phone,
        "office_location": p.office_location,
        "qualifications": p.qualifications,
        "specialization": p.specialization,
        "website_url": p.website_url,
        "linkedin_url": p.linkedin_url,
        "photo_file_id": p.photo_file_id,
        "photo_url": photo["view_url"] if photo else "",
        "photo": photo,
        "is_featured_dean": bool(p.is_featured_dean),
        "display_order": p.display_order,
        "is_published": bool(p.is_published),
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


@optional_auth
def people_list_create_view(request):
    if request.method == "GET":
        page, limit, offset = parse_pagination(request.GET, 12, 100)
        search = clean_str(request.GET.get("search"), 120)
        cat_id = clean_nullable_int(request.GET.get("category_id"))
        dept = clean_str(request.GET.get("department"), 120)
        include_unpub = bool(request.portal_user and request.GET.get("includeUnpublished") == "1")

        qs = Person.objects.select_related("category", "photo_file")
        if not include_unpub:
            qs = qs.filter(is_published=1)
        if cat_id:
            qs = qs.filter(category_id=cat_id)
        if dept:
            qs = qs.filter(department__iexact=dept)
        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(designation__icontains=search)
                | Q(department__icontains=search)
                | Q(specialization__icontains=search)
                | Q(bio__icontains=search)
                | Q(email__icontains=search)
            )

        total = qs.count()
        rows = qs.order_by("-is_featured_dean", "display_order", "full_name")[offset : offset + limit]

        dept_qs = Person.objects.exclude(department="")
        if not include_unpub:
            dept_qs = dept_qs.filter(is_published=1)
        departments = sorted(set(dept_qs.values_list("department", flat=True)), key=str.lower)

        dean = (
            Person.objects.select_related("category", "photo_file")
            .filter(is_featured_dean=1, is_published=1)
            .order_by("display_order", "id")
            .first()
        )

        return JsonResponse(
            {
                "items": [_serialize_person(p) for p in rows],
                "featured_dean": _serialize_person(dean) if dean else None,
                "departments": departments,
                "pagination": {
                    "page": page,
                    "limit": limit,
                    "total": total,
                    "totalPages": max(1, math.ceil(total / limit)),
                },
            }
        )

    if request.method == "POST":
        return _create_person(request)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _create_person(request):
    data, files = get_multipart_data_and_files(request)
    full_name = clean_str(data.get("full_name"), 160)
    if not full_name:
        return JsonResponse({"error": "Full name is required."}, status=400)

    email = clean_str(data.get("email"), 200)
    if email and not is_valid_email(email):
        return JsonResponse({"error": "Please provide a valid email address."}, status=400)

    website_url = clean_str(data.get("website_url"), 300)
    linkedin_url = clean_str(data.get("linkedin_url"), 300)
    if not is_valid_url(website_url) or not is_valid_url(linkedin_url):
        return JsonResponse(
            {"error": "Website and LinkedIn URLs must start with http:// or https://."}, status=400
        )

    uploaded_photo_id = None
    try:
        photo_file = files.get("photo") if files else None
        if photo_file:
            stored = save_uploaded_file(photo_file, "people", request.portal_user.id, mode="image")
            uploaded_photo_id = stored["id"]

        is_dean = clean_bool_int(data.get("is_featured_dean"), 0)
        try:
            display_order = int(data.get("display_order") or 0)
        except (ValueError, TypeError):
            display_order = 0
        now = utc_now_str()

        with transaction.atomic():
            if is_dean == 1:
                Person.objects.filter(is_featured_dean=1).update(is_featured_dean=0)
            p = Person.objects.create(
                full_name=full_name,
                designation=clean_str(data.get("designation"), 160),
                department=clean_str(data.get("department"), 160),
                category_id=clean_nullable_int(data.get("category_id")),
                bio=clean_str(data.get("bio"), 5000),
                message=clean_str(data.get("message"), 5000),
                email=email,
                phone=clean_str(data.get("phone"), 50),
                office_location=clean_str(data.get("office_location"), 160),
                qualifications=clean_str(data.get("qualifications"), 300),
                specialization=clean_str(data.get("specialization"), 300),
                website_url=website_url,
                linkedin_url=linkedin_url,
                photo_file_id=uploaded_photo_id,
                is_featured_dean=is_dean,
                display_order=display_order,
                is_published=clean_bool_int(data.get("is_published"), 1),
                created_by_id=request.portal_user.id,
                created_at=now,
                updated_at=now,
            )

        p = Person.objects.select_related("category", "photo_file").get(id=p.id)
        log_audit(
            request.portal_user.id,
            "person_created",
            "person",
            p.id,
            {"full_name": full_name},
            get_client_ip(request),
        )
        return JsonResponse(
            {"item": _serialize_person(p), "message": f"{full_name} added successfully."},
            status=201,
        )
    except Exception:
        if uploaded_photo_id:
            delete_file_if_unreferenced(uploaded_photo_id)
        raise


@optional_auth
def person_detail_view(request, person_id: int):
    existing = Person.objects.select_related("category", "photo_file").filter(id=person_id).first()
    if not existing or (request.method == "GET" and not existing.is_published and not request.portal_user):
        return JsonResponse({"error": "Person not found."}, status=404)

    if request.method == "GET":
        return JsonResponse({"item": _serialize_person(existing)})

    if request.method == "PUT":
        return _update_person(request, existing)

    if request.method == "DELETE":
        return _delete_person(request, existing)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _update_person(request, existing: Person):
    data, files = get_multipart_data_and_files(request)
    full_name = clean_str(data.get("full_name", existing.full_name), 160)
    if not full_name:
        return JsonResponse({"error": "Full name is required."}, status=400)

    email = clean_str(data.get("email"), 200) if "email" in data else existing.email
    if email and not is_valid_email(email):
        return JsonResponse({"error": "Please provide a valid email address."}, status=400)

    website_url = clean_str(data.get("website_url"), 300) if "website_url" in data else existing.website_url
    linkedin_url = clean_str(data.get("linkedin_url"), 300) if "linkedin_url" in data else existing.linkedin_url
    if not is_valid_url(website_url) or not is_valid_url(linkedin_url):
        return JsonResponse(
            {"error": "Website and LinkedIn URLs must start with http:// or https://."}, status=400
        )

    old_photo_id = existing.photo_file_id
    new_photo_id = None
    photo_file_id = old_photo_id

    try:
        photo_file = files.get("photo") if files else None
        if photo_file:
            stored = save_uploaded_file(photo_file, "people", request.portal_user.id, mode="image")
            new_photo_id = stored["id"]
            photo_file_id = new_photo_id
        elif clean_bool_int(data.get("remove_photo"), 0) == 1:
            photo_file_id = None

        is_dean = (
            clean_bool_int(data.get("is_featured_dean"))
            if "is_featured_dean" in data
            else existing.is_featured_dean
        )

        with transaction.atomic():
            if is_dean == 1:
                Person.objects.filter(is_featured_dean=1).exclude(id=existing.id).update(is_featured_dean=0)
            existing.full_name = full_name
            if "designation" in data:
                existing.designation = clean_str(data.get("designation"), 160)
            if "department" in data:
                existing.department = clean_str(data.get("department"), 160)
            if "category_id" in data:
                existing.category_id = clean_nullable_int(data.get("category_id"))
            if "bio" in data:
                existing.bio = clean_str(data.get("bio"), 5000)
            if "message" in data:
                existing.message = clean_str(data.get("message"), 5000)
            existing.email = email
            if "phone" in data:
                existing.phone = clean_str(data.get("phone"), 50)
            if "office_location" in data:
                existing.office_location = clean_str(data.get("office_location"), 160)
            if "qualifications" in data:
                existing.qualifications = clean_str(data.get("qualifications"), 300)
            if "specialization" in data:
                existing.specialization = clean_str(data.get("specialization"), 300)
            existing.website_url = website_url
            existing.linkedin_url = linkedin_url
            existing.photo_file_id = photo_file_id
            existing.is_featured_dean = is_dean
            if "display_order" in data:
                try:
                    existing.display_order = int(data.get("display_order") or 0)
                except (ValueError, TypeError):
                    pass
            if "is_published" in data:
                existing.is_published = clean_bool_int(data.get("is_published"))
            existing.updated_at = utc_now_str()
            existing.save()

        if old_photo_id and old_photo_id != photo_file_id:
            delete_file_if_unreferenced(old_photo_id)

        p = Person.objects.select_related("category", "photo_file").get(id=existing.id)
        log_audit(
            request.portal_user.id,
            "person_updated",
            "person",
            p.id,
            {"full_name": full_name},
            get_client_ip(request),
        )
        return JsonResponse({"item": _serialize_person(p), "message": f"{full_name} updated successfully."})
    except Exception:
        if new_photo_id:
            delete_file_if_unreferenced(new_photo_id)
        raise


@require_auth
def _delete_person(request, existing: Person):
    pid, name, photo_id = existing.id, existing.full_name, existing.photo_file_id
    existing.delete()
    if photo_id:
        delete_file_if_unreferenced(photo_id)
    log_audit(
        request.portal_user.id,
        "person_deleted",
        "person",
        pid,
        {"full_name": name},
        get_client_ip(request),
    )
    return JsonResponse({"message": f"{name} removed successfully."})
