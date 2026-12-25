"""Contact / inquiry form submission (public) & admin inbox management."""

import math
from django.http import JsonResponse
from portal.auth_utils import require_auth
from portal.helpers import (
    clean_str,
    get_request_data,
    is_valid_email,
    parse_pagination,
    utc_now_str,
)
from portal.models import ContactMessage
from su_portal.middleware import get_client_ip, rate_limiter


def _serialize_msg(m: ContactMessage):
    return {
        "id": m.id,
        "name": m.name,
        "email": m.email,
        "phone": m.phone,
        "subject": m.subject,
        "message": m.message,
        "status": m.status,
        "admin_notes": m.admin_notes,
        "created_at": m.created_at,
        "updated_at": m.updated_at,
    }


def contacts_list_create_view(request):
    if request.method == "POST":
        ip = get_client_ip(request)
        if not rate_limiter.allow(f"contact:{ip}", 10, 15 * 60):
            return JsonResponse(
                {"error": "Too many messages sent. Please try again in a few minutes."},
                status=429,
            )
        body = get_request_data(request)
        name = clean_str(body.get("name"), 140)
        email = clean_str(body.get("email"), 200)
        phone = clean_str(body.get("phone"), 50)
        subject = clean_str(body.get("subject"), 200)
        message = clean_str(body.get("message"), 4000)
        if not name or not email or not message:
            return JsonResponse({"error": "Name, email, and message are required."}, status=400)
        if not is_valid_email(email):
            return JsonResponse({"error": "Please enter a valid email address."}, status=400)
        now = utc_now_str()
        m = ContactMessage.objects.create(
            name=name,
            email=email,
            phone=phone,
            subject=subject,
            message=message,
            status="new",
            created_at=now,
            updated_at=now,
        )
        return JsonResponse(
            {"id": m.id, "message": "Thank you! Your message has been sent to the department."},
            status=201,
        )

    if request.method == "GET":
        return _list_messages(request)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _list_messages(request):
    page, limit, offset = parse_pagination(request.GET, 20, 100)
    status = clean_str(request.GET.get("status"), 20)
    qs = ContactMessage.objects.all()
    if status in ("new", "read", "resolved"):
        qs = qs.filter(status=status)
    total = qs.count()
    rows = qs.order_by("-created_at", "-id")[offset : offset + limit]
    return JsonResponse(
        {
            "items": [_serialize_msg(m) for m in rows],
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "totalPages": max(1, math.ceil(total / limit)),
            },
        }
    )


@require_auth
def contact_detail_view(request, msg_id: int):
    existing = ContactMessage.objects.filter(id=msg_id).first()
    if not existing:
        return JsonResponse({"error": "Message not found."}, status=404)

    if request.method == "PUT":
        body = get_request_data(request)
        if body.get("status") in ("new", "read", "resolved"):
            existing.status = body["status"]
        if "admin_notes" in body:
            existing.admin_notes = clean_str(body.get("admin_notes"), 2000)
        existing.updated_at = utc_now_str()
        existing.save()
        return JsonResponse({"item": _serialize_msg(existing), "message": "Message updated."})

    if request.method == "DELETE":
        existing.delete()
        return JsonResponse({"message": "Message deleted successfully."})

    return JsonResponse({"error": "Method not allowed."}, status=405)
