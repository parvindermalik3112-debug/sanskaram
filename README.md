# Sanskaram University Portal — Python Django + Pillow Backend

The backend has been converted from Node.js/Express to **Python Django + Pillow**, preserving 100% of:
- Your existing scrollytelling frontend (`home.html`, `homestyl.css`, `homes.js`, official Sanskaram crest & chapter images)
- Your existing Admin Dashboard design and UI (`/admin` — `admin/index.html`, `admin/admin.css`, `admin/admin.js`)
- Your existing SQLite database (`data/university.db`) and uploaded files (`storage/uploads/`)
- All REST API endpoints, JWT cookie sessions, bcrypt hashes, and security rules

## Architecture Overview

- **Backend Framework**: Python Django 4.2 LTS (`su_portal/` + `portal/`)
- **Image Processing**: **Pillow** (`portal/upload_utils.py`) — verifies image signatures/integrity, matches content format to extension, applies EXIF auto-orientation, strips risky metadata, and automatically downscales oversized uploads (`people`: max 1000px, `site`: max 2000px, `general`: max 1800px) while preserving transparency and animated GIFs
- **Database**: SQLite (`data/university.db`, WAL mode, foreign keys enforced) mapped cleanly via Django ORM models (`portal/models.py`) to the schema in `portal/schema.sql`
- **File Storage**: Disk-backed secure storage under `storage/uploads/` served with HTTP Range (`206 Partial Content`) streaming for large PDFs, download tracking, magic-byte `%PDF-` / archive validation, and SVG active-content XSS rejection
- **Authentication**: `PyJWT` (`HttpOnly`, `SameSite=Lax` cookie `su_admin_token`) + `bcrypt` password hashing (compatible with existing Node `bcryptjs` hashes!) + rate limiting on login/contact
- **Security Headers**: Strict CSP (`upgrade-insecure-requests` disabled on local HTTP dev, enabled when `COOKIE_SECURE=true`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, and strict static asset allowlist

## Quick Start

### 1. Create Virtual Environment & Install Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure `.env`
Copy `.env.example` to `.env` if you haven't already:
```bash
cp .env.example .env
```
Key settings: `PORT`, `HOST`, `JWT_SECRET`, `COOKIE_SECURE`, `DATABASE_PATH`, `UPLOAD_DIR`, `MAX_PDF_SIZE_MB`, `MAX_IMAGE_SIZE_MB`, `MAX_FILES_PER_UPLOAD`, `IMAGE_QUALITY`.

### 3. Initialize Schema & Default Content (Idempotent)
```bash
.venv/bin/python manage.py seed_portal
```

### 4. Create or Update an Admin Account
```bash
.venv/bin/python manage.py setup_admin
```
Or non-interactively using environment variables:
```bash
ADMIN_NAME="Admin" ADMIN_EMAIL="admin@sanskaramuniversity.com" ADMIN_PASSWORD="YourStrongPassword!" .venv/bin/python manage.py setup_admin
```

### 5. Run the Server
```bash
.venv/bin/python manage.py runserver 127.0.0.1:3000
```
- Public website: `http://127.0.0.1:3000/`
- Admin dashboard: `http://127.0.0.1:3000/admin`

## Running Automated Verification
```bash
.venv/bin/python tests/test_django_api.py
```
Verifies Django API parity, Pillow image validation & auto-resizing, fake/corrupted file rejection, multi-PDF upload & version replacement, HTTP Range `206`, download tracking, CRUD across all modules, auth protection, and static-file exposure protection.

## Production Deployment Notes
1. Set `DJANGO_ENV=production`, `COOKIE_SECURE=true`, `ALLOWED_HOSTS=yourdomain.com`, and a strong random `JWT_SECRET`.
2. Serve behind Gunicorn + Nginx/Caddy for TLS termination:
   ```bash
   pip install gunicorn
   gunicorn su_portal.wsgi:application --bind 0.0.0.0:3000 --workers 3
   ```
3. Persist and back up `data/university.db` and `storage/uploads/`.
4. Remove `ADMIN_PASSWORD` from `.env` after initial admin setup.
