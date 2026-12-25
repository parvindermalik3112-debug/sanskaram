"""End-to-end automated verification for the Django + Pillow Sanskaram University Portal."""

import io
import json
import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

tmp_root = Path(tempfile.mkdtemp(prefix="su-django-test-"))
os.environ["DJANGO_ENV"] = "test"
os.environ["DATABASE_PATH"] = str(tmp_root / "test.db")
os.environ["UPLOAD_DIR"] = str(tmp_root / "uploads")
os.environ["JWT_SECRET"] = secrets.token_hex(48)
os.environ["DJANGO_SETTINGS_MODULE"] = "su_portal.settings"

import django

django.setup()

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image
from portal.apps import ensure_schema
from portal.auth_utils import hash_password
from portal.helpers import utc_now_str
from portal.models import User

VALID_PDF_1 = b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
VALID_PDF_2 = b"%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
CORRUPT_PDF = b"not really a pdf at all!"


def make_png_bytes(width=1200, height=1200):
    img = Image.new("RGB", (width, height), (16, 43, 78))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main():
    try:
        ensure_schema()
        test_email = "testadmin@sanskaramuniversity.example"
        test_pass = f"TestPass!{secrets.token_hex(4)}"
        now = utc_now_str()
        User.objects.create(
            name="Test Admin",
            email=test_email,
            password_hash=hash_password(test_pass),
            role="superadmin",
            is_active=1,
            created_at=now,
            updated_at=now,
        )

        client = Client()

        # 1. Health & static security
        h = client.get("/api/health")
        assert h.status_code == 200 and h.json()["backend"] == "django"
        assert client.get("/").status_code == 200
        adm = client.get("/admin/")
        assert adm.status_code == 200
        assert "upgrade-insecure-requests" not in adm.headers.get("Content-Security-Policy", "")
        assert client.get("/manage.py").status_code == 404
        assert client.get("/requirements.txt").status_code == 404
        assert client.get("/.env").status_code == 404
        assert client.get("/su_portal/settings.py").status_code == 404

        # 2. Unauthorized protection
        assert client.get("/api/auth/me").status_code == 401
        assert client.post("/api/people", json.dumps({"full_name": "Nope"}), content_type="application/json").status_code == 401
        assert client.post("/api/documents").status_code == 401
        assert client.get("/api/contacts").status_code == 401

        # 3. Login
        assert client.post("/api/auth/login", json.dumps({"email": test_email, "password": "wrong"}), content_type="application/json").status_code == 401
        login = client.post("/api/auth/login", json.dumps({"email": test_email, "password": test_pass}), content_type="application/json")
        assert login.status_code == 200
        assert client.get("/api/auth/me").status_code == 200

        # 4. Categories CRUD + duplicate check
        cat = client.post("/api/categories", json.dumps({"scope": "people", "name": "Faculty"}), content_type="application/json")
        assert cat.status_code == 201
        cat_id = cat.json()["item"]["id"]
        assert client.post("/api/categories", json.dumps({"scope": "people", "name": "Faculty"}), content_type="application/json").status_code == 409
        dcat = client.post("/api/categories", json.dumps({"scope": "document", "name": "Syllabus"}), content_type="application/json")
        dcat_id = dcat.json()["item"]["id"]

        # 5. Pillow image validation & auto-resizing in People CRUD
        big_png = make_png_bytes(1600, 1400)
        p_resp = client.post(
            "/api/people",
            {
                "full_name": "Dr. Asha Verma",
                "designation": "Professor & Dean",
                "department": "Computer Science",
                "category_id": str(cat_id),
                "email": "asha@sanskaramuniversity.example",
                "is_featured_dean": "1",
                "photo": SimpleUploadedFile("dean.png", big_png, content_type="image/png"),
            },
        )
        assert p_resp.status_code == 201, p_resp.content
        person = p_resp.json()["item"]
        assert person["is_featured_dean"] is True
        # Confirm Pillow resized 1600x1400 down to fit (1000, 1000)
        photo_resp = client.get(person["photo_url"])
        assert photo_resp.status_code == 200
        photo_bytes = b"".join(photo_resp.streaming_content)
        with Image.open(io.BytesIO(photo_bytes)) as saved_img:
            assert max(saved_img.size) <= 1000, f"Expected Pillow resize <=1000, got {saved_img.size}"

        # Reject fake PNG, extension mismatch, and XSS SVG
        bad_img = client.post(
            "/api/people",
            {"full_name": "Bad PNG", "photo": SimpleUploadedFile("fake.png", b"not a png", content_type="image/png")},
        )
        assert bad_img.status_code == 400
        mismatch = client.post(
            "/api/people",
            {"full_name": "Mismatch", "photo": SimpleUploadedFile("fake.jpg", big_png, content_type="image/jpeg")},
        )
        assert mismatch.status_code == 400
        bad_svg = client.post(
            "/api/people",
            {"full_name": "XSS SVG", "photo": SimpleUploadedFile("x.svg", b"<svg><script>alert(1)</script></svg>", content_type="image/svg+xml")},
        )
        assert bad_svg.status_code == 400

        # 6. Multi-PDF upload, corrupted PDF rejection, replace & version history, Range 206, download counter
        assert client.post("/api/documents", {"files": SimpleUploadedFile("bad.pdf", CORRUPT_PDF, content_type="application/pdf")}).status_code == 400
        assert client.post("/api/documents", {"files": SimpleUploadedFile("evil.sh", b"#!/bin/sh", content_type="text/plain")}).status_code == 400

        docs_up = client.post(
            "/api/documents",
            {
                "category_id": str(dcat_id),
                "folder_path": "BTech/2026",
                "files": [
                    SimpleUploadedFile("Syllabus_Sem1.pdf", VALID_PDF_1, content_type="application/pdf"),
                    SimpleUploadedFile("Syllabus_Sem2.pdf", VALID_PDF_2, content_type="application/pdf"),
                ],
            },
        )
        assert docs_up.status_code == 201
        uploaded = docs_up.json()["items"]
        assert len(uploaded) == 2

        # Replace PDF via multipart PUT
        from django.test.client import MULTIPART_CONTENT, encode_multipart, BOUNDARY

        body = encode_multipart(
            BOUNDARY,
            {
                "title": "B.Tech Syllabus Sem 1 (Updated)",
                "change_note": "Revised unit 3",
                "file": SimpleUploadedFile("Syllabus_Sem1_v2.pdf", VALID_PDF_2, content_type="application/pdf"),
            },
        )
        rep = client.put(f'/api/documents/{uploaded[0]["id"]}', data=body, content_type=MULTIPART_CONTENT)
        assert rep.status_code == 200, rep.content
        assert rep.json()["item"]["version"] == "1.1"
        detail = client.get(f'/api/documents/{uploaded[0]["id"]}').json()["item"]
        assert len(detail["versions"]) == 2

        # Range 206 & download counter
        r206 = client.get(detail["view_url"], HTTP_RANGE="bytes=0-15")
        assert r206.status_code == 206
        assert client.get(detail["download_url"]).status_code == 200
        assert client.get(f'/api/documents/{uploaded[0]["id"]}').json()["item"]["download_count"] == 1

        # 7. Assignments + attachment add/remove
        a_resp = client.post(
            "/api/assignments",
            {
                "title": "DSA Assignment 1",
                "subject": "Data Structures",
                "course_code": "CS-201",
                "semester": "Semester 3",
                "deadline": "2026-12-31",
                "material_type": "assignment",
                "primary_file": SimpleUploadedFile("a1.pdf", VALID_PDF_1, content_type="application/pdf"),
                "attachments": SimpleUploadedFile("rubric.pdf", VALID_PDF_2, content_type="application/pdf"),
            },
        )
        assert a_resp.status_code == 201
        assgn = a_resp.json()["item"]
        assert len(assgn["attachments"]) == 1
        assert client.delete(f'/api/assignments/{assgn["id"]}/attachments/{assgn["attachments"][0]["id"]}').status_code == 200

        # 8. News, Committees, Settings + Pillow branding image
        news = client.post("/api/news", json.dumps({"title": "Tech Fest 2026", "event_type": "event", "event_date": "2026-11-15"}), content_type="application/json")
        assert news.status_code == 201
        comm = client.post("/api/committees", json.dumps({"name": "Coding Club", "chairperson_name": "Dr. Asha Verma"}), content_type="application/json")
        assert comm.status_code == 201
        assert client.put("/api/settings", json.dumps({"settings": {"university_name": "Sanskaram Test"}}), content_type="application/json").status_code == 200
        assert client.post("/api/settings/image/logo_url", {"image": SimpleUploadedFile("logo.png", make_png_bytes(400, 400), content_type="image/png")}).status_code == 200

        # 9. Global search & Contact form & Stats
        s = client.get("/api/search?q=Asha").json()
        assert len(s["people"]) == 1 and len(s["committees"]) == 1
        msg = client.post("/api/contacts", json.dumps({"name": "Student", "email": "s@example.com", "message": "Hello"}), content_type="application/json")
        assert msg.status_code == 201
        mid = msg.json()["id"]
        assert client.put(f"/api/contacts/{mid}", json.dumps({"status": "resolved"}), content_type="application/json").status_code == 200
        assert client.delete(f"/api/contacts/{mid}").status_code == 200
        stats = client.get("/api/search/stats").json()["counts"]
        assert stats["people"] == 1 and stats["documents"] == 2 and stats["assignments"] == 1

        # 10. Cleanup deletes & logout
        assert client.delete(f'/api/assignments/{assgn["id"]}').status_code == 200
        assert client.delete(f'/api/documents/{uploaded[0]["id"]}').status_code == 200
        assert client.delete(f'/api/documents/{uploaded[1]["id"]}').status_code == 200
        assert client.delete(f'/api/people/{person["id"]}').status_code == 200
        assert client.delete(f'/api/news/{news.json()["item"]["id"]}').status_code == 200
        assert client.delete(f'/api/committees/{comm.json()["item"]["id"]}').status_code == 200
        assert client.delete(f"/api/categories/{cat_id}").status_code == 200
        assert client.delete(f"/api/categories/{dcat_id}").status_code == 200
        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/auth/me").status_code == 401

        print("ALL DJANGO + PILLOW API & SECURITY VERIFICATION TESTS PASSED!")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    main()
