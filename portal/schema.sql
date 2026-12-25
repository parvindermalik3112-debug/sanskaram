-- Sanskaram University - School of Engineering & Technology
-- Scalable relational SQLite schema (foreign keys enforced)

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- 1. Admin / Staff Users (Role-based access control)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'editor' CHECK (role IN ('superadmin', 'admin', 'editor')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    last_login_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Managed Files Registry (Single source of truth for uploaded files)
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    original_name TEXT NOT NULL,
    stored_name TEXT NOT NULL UNIQUE,
    storage_folder TEXT NOT NULL CHECK (storage_folder IN ('pdfs', 'assignments', 'people', 'site', 'general')),
    mime_type TEXT NOT NULL,
    extension TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    sha256 TEXT NOT NULL,
    is_public INTEGER NOT NULL DEFAULT 1 CHECK (is_public IN (0, 1)),
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 3. Categories & Folders (Reusable across people, documents, assignments, news, committees)
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL CHECK (scope IN ('people', 'document', 'assignment', 'news', 'committee')),
    name TEXT NOT NULL,
    slug TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    parent_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (scope, slug)
);

-- 4. People Directory (Unlimited, dynamic faculty, staff, leadership, researchers, etc.)
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    designation TEXT NOT NULL DEFAULT '',
    department TEXT NOT NULL DEFAULT '',
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    bio TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    office_location TEXT NOT NULL DEFAULT '',
    qualifications TEXT NOT NULL DEFAULT '',
    specialization TEXT NOT NULL DEFAULT '',
    website_url TEXT NOT NULL DEFAULT '',
    linkedin_url TEXT NOT NULL DEFAULT '',
    photo_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
    is_featured_dean INTEGER NOT NULL DEFAULT 0 CHECK (is_featured_dean IN (0, 1)),
    display_order INTEGER NOT NULL DEFAULT 0,
    is_published INTEGER NOT NULL DEFAULT 1 CHECK (is_published IN (0, 1)),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 5. Documents & PDFs Library (Multiple versions, categories/folders, metadata)
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    folder_path TEXT NOT NULL DEFAULT '',
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE RESTRICT,
    version TEXT NOT NULL DEFAULT '1.0',
    tags TEXT NOT NULL DEFAULT '',
    academic_year TEXT NOT NULL DEFAULT '',
    download_count INTEGER NOT NULL DEFAULT 0,
    is_published INTEGER NOT NULL DEFAULT 1 CHECK (is_published IN (0, 1)),
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 6. Document Version History (Preserves replaced PDF versions cleanly)
CREATE TABLE IF NOT EXISTS document_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    version_label TEXT NOT NULL,
    change_note TEXT NOT NULL DEFAULT '',
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 7. Assignments & Academic Materials
CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    course_code TEXT NOT NULL DEFAULT '',
    semester TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    instructions TEXT NOT NULL DEFAULT '',
    deadline TEXT,
    max_marks TEXT NOT NULL DEFAULT '',
    material_type TEXT NOT NULL DEFAULT 'assignment' CHECK (material_type IN ('assignment', 'notes', 'syllabus', 'lab_manual', 'question_paper', 'other')),
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    primary_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
    is_published INTEGER NOT NULL DEFAULT 1 CHECK (is_published IN (0, 1)),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 8. Additional Supporting Files for Assignments (Multiple attachments per assignment)
CREATE TABLE IF NOT EXISTS assignment_attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    label TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (assignment_id, file_id)
);

-- 9. News, Announcements & Events
CREATE TABLE IF NOT EXISTS news_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    event_type TEXT NOT NULL DEFAULT 'announcement' CHECK (event_type IN ('news', 'event', 'workshop', 'announcement')),
    event_date TEXT,
    location TEXT NOT NULL DEFAULT '',
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    image_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
    attachment_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
    is_featured INTEGER NOT NULL DEFAULT 0 CHECK (is_featured IN (0, 1)),
    is_published INTEGER NOT NULL DEFAULT 1 CHECK (is_published IN (0, 1)),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 10. Committees & Student Activities
CREATE TABLE IF NOT EXISTS committees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    chairperson_name TEXT NOT NULL DEFAULT '',
    members_text TEXT NOT NULL DEFAULT '',
    meeting_schedule TEXT NOT NULL DEFAULT '',
    contact_email TEXT NOT NULL DEFAULT '',
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    document_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
    is_published INTEGER NOT NULL DEFAULT 1 CHECK (is_published IN (0, 1)),
    display_order INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 11. Site Settings & Editable Content Blocks (No code edits required)
CREATE TABLE IF NOT EXISTS site_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL DEFAULT '',
    setting_type TEXT NOT NULL DEFAULT 'text' CHECK (setting_type IN ('text', 'textarea', 'url', 'email', 'phone', 'file_id', 'json')),
    group_name TEXT NOT NULL DEFAULT 'general',
    label TEXT NOT NULL DEFAULT '',
    updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 12. Contact / Inquiry Submissions
CREATE TABLE IF NOT EXISTS contact_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'read', 'resolved')),
    admin_notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 13. Audit Log (Security & traceability for admin actions)
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    details TEXT NOT NULL DEFAULT '',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Indexes for fast searching, filtering, and pagination at scale
CREATE INDEX IF NOT EXISTS idx_categories_scope ON categories(scope, sort_order);
CREATE INDEX IF NOT EXISTS idx_people_category ON people(category_id, display_order);
CREATE INDEX IF NOT EXISTS idx_people_published ON people(is_published, is_featured_dean);
CREATE INDEX IF NOT EXISTS idx_people_name ON people(full_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_documents_category ON documents(category_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_documents_published ON documents(is_published, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_documents_title ON documents(title COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_doc_versions_doc ON document_versions(document_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_assignments_sem_subj ON assignments(semester, subject);
CREATE INDEX IF NOT EXISTS idx_assignments_category ON assignments(category_id, deadline);
CREATE INDEX IF NOT EXISTS idx_assignments_published ON assignments(is_published, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_news_published ON news_events(is_published, event_date DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_committees_order ON committees(is_published, display_order);
CREATE INDEX IF NOT EXISTS idx_contact_status ON contact_messages(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
