"""JWT cookie authentication, bcrypt password verification, and role-based access."""

from datetime import datetime, timedelta, timezone
from functools import wraps
import bcrypt
import jwt
from django.conf import settings
from django.http import JsonResponse
from portal.models import User


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, stored_hash: str) -> bool:
    if not plain_password or not stored_hash:
        return False
    try:
        # Compatible with Node bcryptjs ($2a$ / $2b$) and Python bcrypt hashes
        return bcrypt.checkpw(plain_password.encode("utf-8"), stored_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def sign_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.JWT_EXPIRES_HOURS)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def _decode_token(token: str) -> dict:
    # Allow both string sub (PyJWT 2.15+) and legacy integer sub (Node jsonwebtoken)
    return jwt.decode(
        token,
        settings.JWT_SECRET,
        algorithms=["HS256"],
        options={"verify_sub": False},
    )


def extract_token(request):
    cookie_token = request.COOKIES.get(settings.COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    return None


def set_auth_cookie(response, token: str):
    response.set_cookie(
        settings.COOKIE_NAME,
        token,
        max_age=settings.JWT_EXPIRES_HOURS * 3600,
        httponly=True,
        samesite="Lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )


def clear_auth_cookie(response):
    response.delete_cookie(settings.COOKIE_NAME, path="/", samesite="Lax")


def resolve_user(request):
    token = extract_token(request)
    if not token:
        return None
    try:
        payload = _decode_token(token)
        sub = int(payload.get("sub"))
        user = User.objects.filter(id=sub).first()
        if user and user.is_active:
            return user
    except (jwt.PyJWTError, ValueError, TypeError):
        return None
    return None


def require_auth(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        token = extract_token(request)
        if not token:
            return JsonResponse({"error": "Authentication required. Please sign in."}, status=401)
        try:
            payload = _decode_token(token)
            user = User.objects.filter(id=int(payload.get("sub"))).first()
            if not user or not user.is_active:
                resp = JsonResponse({"error": "Account inactive or not found."}, status=401)
                clear_auth_cookie(resp)
                return resp
            request.portal_user = user
            return view_func(request, *args, **kwargs)
        except (jwt.PyJWTError, ValueError, TypeError):
            resp = JsonResponse(
                {"error": "Session expired or invalid. Please sign in again."}, status=401
            )
            clear_auth_cookie(resp)
            return resp

    return wrapped


def optional_auth(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        request.portal_user = resolve_user(request)
        return view_func(request, *args, **kwargs)

    return wrapped


def require_role(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            user = getattr(request, "portal_user", None)
            if not user:
                return JsonResponse({"error": "Authentication required."}, status=401)
            if user.role not in roles:
                return JsonResponse({"error": "Insufficient permissions for this action."}, status=403)
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator
