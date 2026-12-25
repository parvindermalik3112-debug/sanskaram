"""Categories & folders CRUD views."""

from django.db import connection
from django.http import JsonResponse
from portal.auth_utils import optional_auth, require_auth
from portal.helpers import (
    clean_bool_int,
    clean_nullable_int,
    clean_str,
    get_request_data,
    log_audit,
    slugify_str,
    utc_now_str,
)
from portal.models import Category
from su_portal.middleware import get_client_ip

VALID_SCOPES = {"people", "document", "assignment", "news", "committee"}


def _serialize_category(row):
    return {
        "id": row[0],
        "scope": row[1],
        "name": row[2],
        "slug": row[3],
        "description": row[4],
        "parent_id": row[5],
        "sort_order": row[6],
        "is_active": row[7],
        "created_at": row[8],
        "updated_at": row[9],
        "parent_name": row[10],
        "item_count": row[11],
    }


def _category_dict(c: Category):
    return {
        "id": c.id,
        "scope": c.scope,
        "name": c.name,
        "slug": c.slug,
        "description": c.description,
        "parent_id": c.parent_id,
        "sort_order": c.sort_order,
        "is_active": c.is_active,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


@optional_auth
def categories_list_create_view(request):
    if request.method == "GET":
        scope = clean_str(request.GET.get("scope"), 30)
        include_inactive = bool(request.portal_user and request.GET.get("includeInactive") == "1")
        clauses = []
        params = []
        if scope:
            if scope not in VALID_SCOPES:
                return JsonResponse({"error": "Invalid category scope."}, status=400)
            clauses.append("c.scope = %s")
            params.append(scope)
        if not include_inactive:
            clauses.append("c.is_active = 1")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT c.id, c.scope, c.name, c.slug, c.description, c.parent_id,
                   c.sort_order, c.is_active, c.created_at, c.updated_at,
                   p.name AS parent_name,
                   CASE c.scope
                       WHEN 'people' THEN (SELECT COUNT(*) FROM people WHERE category_id = c.id)
                       WHEN 'document' THEN (SELECT COUNT(*) FROM documents WHERE category_id = c.id)
                       WHEN 'assignment' THEN (SELECT COUNT(*) FROM assignments WHERE category_id = c.id)
                       WHEN 'news' THEN (SELECT COUNT(*) FROM news_events WHERE category_id = c.id)
                       WHEN 'committee' THEN (SELECT COUNT(*) FROM committees WHERE category_id = c.id)
                       ELSE 0
                   END AS item_count
            FROM categories c
            LEFT JOIN categories p ON p.id = c.parent_id
            {where}
            ORDER BY c.scope ASC, c.sort_order ASC, c.name ASC
        """
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            items = [_serialize_category(r) for r in cursor.fetchall()]
        return JsonResponse({"items": items})

    if request.method == "POST":
        return _create_category(request)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _create_category(request):
    body = get_request_data(request)
    scope = clean_str(body.get("scope"), 30)
    name = clean_str(body.get("name"), 120)
    description = clean_str(body.get("description"), 500)
    parent_id = clean_nullable_int(body.get("parent_id"))
    try:
        sort_order = int(body.get("sort_order") or 0)
    except (ValueError, TypeError):
        sort_order = 0
    is_active = clean_bool_int(body.get("is_active"), 1)

    if scope not in VALID_SCOPES:
        return JsonResponse(
            {"error": "Scope must be one of: people, document, assignment, news, committee."},
            status=400,
        )
    if not name:
        return JsonResponse({"error": "Category name is required."}, status=400)

    slug = slugify_str(body.get("slug") or name)
    if Category.objects.filter(scope=scope, slug=slug).exists():
        return JsonResponse({"error": f'Category "{name}" already exists in {scope}.'}, status=409)

    now = utc_now_str()
    c = Category.objects.create(
        scope=scope,
        name=name,
        slug=slug,
        description=description,
        parent_id=parent_id,
        sort_order=sort_order,
        is_active=is_active,
        created_at=now,
        updated_at=now,
    )
    log_audit(
        request.portal_user.id,
        "category_created",
        "category",
        c.id,
        {"scope": scope, "name": name},
        get_client_ip(request),
    )
    return JsonResponse({"item": _category_dict(c), "message": "Category created successfully."}, status=201)


@require_auth
def category_detail_view(request, cat_id: int):
    existing = Category.objects.filter(id=cat_id).first()
    if not existing:
        return JsonResponse({"error": "Category not found."}, status=404)

    if request.method == "PUT":
        body = get_request_data(request)
        name = clean_str(body.get("name", existing.name), 120)
        if not name:
            return JsonResponse({"error": "Category name is required."}, status=400)
        slug = slugify_str(body.get("slug") if body.get("slug") is not None else name)
        if Category.objects.filter(scope=existing.scope, slug=slug).exclude(id=cat_id).exists():
            return JsonResponse(
                {"error": "Another category with this name/slug already exists."}, status=409
            )
        parent_id = clean_nullable_int(body.get("parent_id")) if "parent_id" in body else existing.parent_id
        if parent_id == cat_id:
            return JsonResponse({"error": "A category cannot be its own parent."}, status=400)

        existing.name = name
        existing.slug = slug
        existing.description = clean_str(body.get("description", existing.description), 500)
        existing.parent_id = parent_id
        if "sort_order" in body:
            try:
                existing.sort_order = int(body.get("sort_order") or 0)
            except (ValueError, TypeError):
                pass
        if "is_active" in body:
            existing.is_active = clean_bool_int(body.get("is_active"))
        existing.updated_at = utc_now_str()
        existing.save()

        log_audit(
            request.portal_user.id,
            "category_updated",
            "category",
            cat_id,
            {"name": name},
            get_client_ip(request),
        )
        return JsonResponse({"item": _category_dict(existing), "message": "Category updated successfully."})

    if request.method == "DELETE":
        scope, name = existing.scope, existing.name
        existing.delete()
        log_audit(
            request.portal_user.id,
            "category_deleted",
            "category",
            cat_id,
            {"scope": scope, "name": name},
            get_client_ip(request),
        )
        return JsonResponse(
            {"message": "Category deleted successfully. Associated items remain intact."}
        )

    return JsonResponse({"error": "Method not allowed."}, status=405)
