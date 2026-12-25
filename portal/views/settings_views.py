"""Site settings & branding image upload views (processed with Pillow)."""

from django.db import transaction
from django.http import JsonResponse
from portal.auth_utils import require_auth
from portal.helpers import (
    clean_str,
    delete_file_if_unreferenced,
    get_multipart_data_and_files,
    get_request_data,
    log_audit,
    utc_now_str,
)
from portal.models import SiteSetting
from portal.upload_utils import save_uploaded_file
from su_portal.middleware import get_client_ip

IMAGE_SETTING_KEYS = {
    "logo_url",
    "powered_by_logo_url",
    "about_image_url",
    "hero_bg_url",
    "dean_fallback_image_url",
}

ALLOWED_TEXT_KEYS = {
    "university_name",
    "school_name",
    "contact_email",
    "contact_phone",
    "contact_address",
    "hero_title",
    "hero_subtitle",
    "about_title",
    "about_paragraph_1",
    "about_paragraph_2",
    "dean_section_title",
    "academics_card_text",
    "news_card_text",
    "committee_card_text",
    "footer_note",
    "powered_by_label",
    "accessibility_note",
}


def _build_settings_response():
    rows = list(SiteSetting.objects.order_by("group_name", "setting_key"))
    settings_map = {}
    items = []
    for r in rows:
        if r.setting_type == "file_id" and r.setting_value:
            settings_map[r.setting_key] = f"/api/files/{r.setting_value}"
            try:
                settings_map[f"{r.setting_key}_id"] = int(r.setting_value)
            except ValueError:
                pass
        else:
            settings_map[r.setting_key] = r.setting_value
        items.append(
            {
                "setting_key": r.setting_key,
                "setting_value": r.setting_value,
                "setting_type": r.setting_type,
                "group_name": r.group_name,
                "label": r.label,
                "updated_at": r.updated_at,
            }
        )
    return settings_map, items


def settings_view(request):
    if request.method == "GET":
        settings_map, items = _build_settings_response()
        return JsonResponse({"settings": settings_map, "items": items})

    if request.method == "PUT":
        return _update_settings(request)

    return JsonResponse({"error": "Method not allowed."}, status=405)


@require_auth
def _update_settings(request):
    body = get_request_data(request)
    updates = body.get("settings") if isinstance(body.get("settings"), dict) else body
    if not isinstance(updates, dict):
        return JsonResponse({"error": "Settings payload is required."}, status=400)

    now = utc_now_str()
    updated_keys = []
    with transaction.atomic():
        for key, val in updates.items():
            if key not in ALLOWED_TEXT_KEYS:
                continue
            updated_keys.append(key)
            SiteSetting.objects.update_or_create(
                setting_key=key,
                defaults={
                    "setting_value": clean_str(val, 4000),
                    "setting_type": "text",
                    "group_name": "general",
                    "updated_by_id": request.portal_user.id,
                    "updated_at": now,
                },
            )

    log_audit(
        request.portal_user.id,
        "settings_updated",
        "site_settings",
        None,
        {"keys": updated_keys},
        get_client_ip(request),
    )
    settings_map, _ = _build_settings_response()
    return JsonResponse({"settings": settings_map, "message": "Website content updated successfully."})


@require_auth
def settings_image_upload_view(request, key: str):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed."}, status=405)
    if key not in IMAGE_SETTING_KEYS:
        return JsonResponse({"error": "Invalid site image setting key."}, status=400)

    _, files = get_multipart_data_and_files(request)
    img = files.get("image") if files else None
    if not img:
        return JsonResponse({"error": "Please select an image to upload."}, status=400)

    existing = SiteSetting.objects.filter(setting_key=key).first()
    old_fid = (
        int(existing.setting_value)
        if existing and existing.setting_type == "file_id" and str(existing.setting_value).isdigit()
        else None
    )

    new_fid = None
    try:
        stored = save_uploaded_file(img, "site", request.portal_user.id, mode="image")
        new_fid = stored["id"]
        SiteSetting.objects.update_or_create(
            setting_key=key,
            defaults={
                "setting_value": str(new_fid),
                "setting_type": "file_id",
                "group_name": "branding",
                "updated_by_id": request.portal_user.id,
                "updated_at": utc_now_str(),
            },
        )
        if old_fid and old_fid != new_fid:
            delete_file_if_unreferenced(old_fid)
        log_audit(
            request.portal_user.id,
            "site_image_updated",
            "site_settings",
            new_fid,
            {"key": key},
            get_client_ip(request),
        )
        return JsonResponse(
            {"key": key, "file": stored, "url": stored["view_url"], "message": "Image updated successfully."}
        )
    except Exception:
        if new_fid:
            delete_file_if_unreferenced(new_fid)
        raise
