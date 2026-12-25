"""Security headers (CSP), optional CORS, API rate-limiting helper, and JSON error handling."""

import json
import time
import threading
from collections import defaultdict
from django.conf import settings
from django.http import HttpResponse, JsonResponse


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = str(message)
        self.status = int(status)


# Simple thread-safe in-memory rate limiter (matches express-rate-limit behavior)
class _RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._buckets = defaultdict(list)

    def allow(self, key: str, max_requests: int, window_seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            hits = [t for t in self._buckets[key] if t > cutoff]
            if len(hits) >= max_requests:
                self._buckets[key] = hits
                return False
            hits.append(now)
            self._buckets[key] = hits
            return True


rate_limiter = _RateLimiter()


def get_client_ip(request) -> str:
    if settings.IS_PROD:
        fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "") or "unknown"


class SecurityHeadersAndCorsMiddleware:
    """Applies CSP headers (with upgrade-insecure-requests disabled on local HTTP) & CORS."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ip = get_client_ip(request)

        # General API rate limit (300 req / min per IP)
        if request.path.startswith("/api/"):
            if not rate_limiter.allow(f"api:{ip}", 300, 60):
                return JsonResponse(
                    {"error": "Too many requests. Please slow down and try again shortly."},
                    status=429,
                )

        # Handle CORS preflight
        origin = request.META.get("HTTP_ORIGIN", "")
        if request.method == "OPTIONS" and settings.ALLOWED_ORIGIN and origin == settings.ALLOWED_ORIGIN:
            resp = HttpResponse(status=204)
            self._attach_cors(resp, origin)
            return resp

        response = self.get_response(request)

        # CSP — matches Express helmet config; omits upgrade-insecure-requests on local HTTP
        csp_parts = [
            "default-src 'self'",
            "base-uri 'self'",
            "font-src 'self' data:",
            "form-action 'self'",
            "frame-ancestors 'self'",
            "img-src 'self' data: blob: https://images.unsplash.com",
            "object-src 'self'",
            "script-src 'self'",
            "script-src-attr 'none'",
            "style-src 'self' 'unsafe-inline'",
            "frame-src 'self' blob:",
            "connect-src 'self'",
        ]
        if settings.COOKIE_SECURE:
            csp_parts.append("upgrade-insecure-requests")

        # Don't override stricter SVG CSP set by file view
        if "Content-Security-Policy" not in response:
            response["Content-Security-Policy"] = "; ".join(csp_parts)

        response.setdefault("X-Content-Type-Options", "nosniff")
        response.setdefault("Referrer-Policy", "no-referrer")
        response.setdefault("X-Frame-Options", "SAMEORIGIN")

        if settings.ALLOWED_ORIGIN and origin == settings.ALLOWED_ORIGIN:
            self._attach_cors(response, origin)

        return response

    @staticmethod
    def _attach_cors(response, origin):
        response["Access-Control-Allow-Origin"] = origin
        response["Access-Control-Allow-Credentials"] = "true"
        response["Access-Control-Allow-Methods"] = "GET,POST,PUT,PATCH,DELETE,OPTIONS"
        response["Access-Control-Allow-Headers"] = "Content-Type,Authorization"


class ApiExceptionMiddleware:
    """Converts ApiError and unexpected errors on /api/* into clean JSON responses."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if isinstance(exception, ApiError):
            return JsonResponse({"error": exception.message}, status=exception.status)
        if request.path.startswith("/api/"):
            if settings.IS_PROD:
                return JsonResponse({"error": "An unexpected server error occurred."}, status=500)
            return JsonResponse({"error": str(exception) or "Server error."}, status=500)
        return None


def parse_json_body(request) -> dict:
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}
