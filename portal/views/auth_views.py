"""Authentication & admin user management views (JWT cookie + bcrypt)."""

from django.http import JsonResponse
from portal.auth_utils import (
    clear_auth_cookie,
    hash_password,
    require_auth,
    require_role,
    set_auth_cookie,
    sign_token,
    verify_password,
)
from portal.helpers import (
    clean_str,
    get_request_data,
    is_valid_email,
    log_audit,
    utc_now_str,
)
from portal.models import User
from su_portal.middleware import get_client_ip, rate_limiter


def login_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed."}, status=405)

    ip = get_client_ip(request)
    if not rate_limiter.allow(f"login:{ip}", 15, 15 * 60):
        return JsonResponse(
            {"error": "Too many login attempts. Please wait 15 minutes and try again."},
            status=429,
        )

    body = get_request_data(request)
    email = clean_str(body.get("email"), 200).lower()
    password = str(body.get("password") or "")

    if not email or not password:
        return JsonResponse({"error": "Email and password are required."}, status=400)

    user = User.objects.filter(email__iexact=email).first()
    if not user or not user.is_active:
        return JsonResponse({"error": "Invalid email or password."}, status=401)

    if not verify_password(password, user.password_hash):
        log_audit(user.id, "login_failed", "user", user.id, "Invalid password", ip)
        return JsonResponse({"error": "Invalid email or password."}, status=401)

    now = utc_now_str()
    User.objects.filter(id=user.id).update(last_login_at=now, updated_at=now)

    token = sign_token(user)
    resp = JsonResponse(
        {
            "user": {
                "id": user.id,
                "name": user.name,
                "email": user.email,
                "role": user.role,
            },
            "message": "Signed in successfully.",
        }
    )
    set_auth_cookie(resp, token)
    log_audit(user.id, "login_success", "user", user.id, "", ip)
    return resp


def logout_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    resp = JsonResponse({"message": "Signed out successfully."})
    clear_auth_cookie(resp)
    return resp


@require_auth
def me_view(request):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    u = request.portal_user
    return JsonResponse(
        {
            "user": {
                "id": u.id,
                "name": u.name,
                "email": u.email,
                "role": u.role,
                "is_active": u.is_active,
            }
        }
    )


@require_auth
def change_password_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed."}, status=405)

    body = get_request_data(request)
    current_password = str(body.get("currentPassword") or "")
    new_password = str(body.get("newPassword") or "")

    if not current_password or not new_password:
        return JsonResponse(
            {"error": "Current password and new password are required."}, status=400
        )
    if len(new_password) < 8:
        return JsonResponse(
            {"error": "New password must be at least 8 characters long."}, status=400
        )

    user = request.portal_user
    if not verify_password(current_password, user.password_hash):
        return JsonResponse({"error": "Current password is incorrect."}, status=400)

    User.objects.filter(id=user.id).update(
        password_hash=hash_password(new_password), updated_at=utc_now_str()
    )
    log_audit(user.id, "password_changed", "user", user.id, "", get_client_ip(request))
    return JsonResponse({"message": "Password updated successfully."})


@require_auth
@require_role("superadmin")
def users_list_create_view(request):
    if request.method == "GET":
        users = list(
            User.objects.order_by("-created_at").values(
                "id", "name", "email", "role", "is_active", "last_login_at", "created_at"
            )
        )
        return JsonResponse({"items": users})

    if request.method == "POST":
        body = get_request_data(request)
        name = clean_str(body.get("name"), 120)
        email = clean_str(body.get("email"), 200).lower()
        password = str(body.get("password") or "")
        role = body.get("role") if body.get("role") in ("superadmin", "admin", "editor") else "editor"

        if not name or not is_valid_email(email) or len(password) < 8:
            return JsonResponse(
                {"error": "Valid name, email, and a password of at least 8 characters are required."},
                status=400,
            )
        if User.objects.filter(email__iexact=email).exists():
            return JsonResponse({"error": "A user with this email already exists."}, status=409)

        now = utc_now_str()
        u = User.objects.create(
            name=name,
            email=email,
            password_hash=hash_password(password),
            role=role,
            is_active=1,
            created_at=now,
            updated_at=now,
        )
        log_audit(
            request.portal_user.id,
            "user_created",
            "user",
            u.id,
            {"email": email, "role": role},
            get_client_ip(request),
        )
        return JsonResponse(
            {
                "item": {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "is_active": 1},
                "message": "Admin user created successfully.",
            },
            status=201,
        )

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
@require_role("superadmin")
def user_delete_view(request, user_id: int):
    if request.method != "DELETE":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    if user_id == request.portal_user.id:
        return JsonResponse({"error": "You cannot delete your own account."}, status=400)
    deleted, _ = User.objects.filter(id=user_id).delete()
    if deleted == 0:
        return JsonResponse({"error": "User not found."}, status=404)
    log_audit(request.portal_user.id, "user_deleted", "user", user_id, "", get_client_ip(request))
    return JsonResponse({"message": "User removed successfully."})
