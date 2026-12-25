"""Django ORM models mapped cleanly onto the existing SQLite schema."""

from django.db import models


class User(models.Model):
    name = models.TextField()
    email = models.TextField(unique=True)
    password_hash = models.TextField()
    role = models.TextField(default="editor")
    is_active = models.IntegerField(default=1)
    last_login_at = models.TextField(null=True, blank=True)
    created_at = models.TextField(blank=True)
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "users"


class ManagedFile(models.Model):
    original_name = models.TextField()
    stored_name = models.TextField(unique=True)
    storage_folder = models.TextField()
    mime_type = models.TextField()
    extension = models.TextField()
    size_bytes = models.BigIntegerField()
    sha256 = models.TextField()
    is_public = models.IntegerField(default=1)
    uploaded_by = models.ForeignKey(
        User, models.SET_NULL, db_column="uploaded_by", null=True, blank=True
    )
    created_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "files"


class Category(models.Model):
    scope = models.TextField()
    name = models.TextField()
    slug = models.TextField()
    description = models.TextField(default="")
    parent = models.ForeignKey(
        "self", models.SET_NULL, db_column="parent_id", null=True, blank=True
    )
    sort_order = models.IntegerField(default=0)
    is_active = models.IntegerField(default=1)
    created_at = models.TextField(blank=True)
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "categories"


class Person(models.Model):
    full_name = models.TextField()
    designation = models.TextField(default="")
    department = models.TextField(default="")
    category = models.ForeignKey(
        Category, models.SET_NULL, db_column="category_id", null=True, blank=True
    )
    bio = models.TextField(default="")
    message = models.TextField(default="")
    email = models.TextField(default="")
    phone = models.TextField(default="")
    office_location = models.TextField(default="")
    qualifications = models.TextField(default="")
    specialization = models.TextField(default="")
    website_url = models.TextField(default="")
    linkedin_url = models.TextField(default="")
    photo_file = models.ForeignKey(
        ManagedFile, models.SET_NULL, db_column="photo_file_id", null=True, blank=True
    )
    is_featured_dean = models.IntegerField(default=0)
    display_order = models.IntegerField(default=0)
    is_published = models.IntegerField(default=1)
    created_by = models.ForeignKey(
        User, models.SET_NULL, db_column="created_by", null=True, blank=True
    )
    created_at = models.TextField(blank=True)
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "people"


class Document(models.Model):
    title = models.TextField()
    description = models.TextField(default="")
    category = models.ForeignKey(
        Category, models.SET_NULL, db_column="category_id", null=True, blank=True
    )
    folder_path = models.TextField(default="")
    file = models.ForeignKey(ManagedFile, models.DO_NOTHING, db_column="file_id")
    version = models.TextField(default="1.0")
    tags = models.TextField(default="")
    academic_year = models.TextField(default="")
    download_count = models.IntegerField(default=0)
    is_published = models.IntegerField(default=1)
    uploaded_by = models.ForeignKey(
        User, models.SET_NULL, db_column="uploaded_by", null=True, blank=True
    )
    created_at = models.TextField(blank=True)
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "documents"


class DocumentVersion(models.Model):
    document = models.ForeignKey(
        Document, models.CASCADE, db_column="document_id", related_name="versions"
    )
    file = models.ForeignKey(ManagedFile, models.CASCADE, db_column="file_id")
    version_label = models.TextField()
    change_note = models.TextField(default="")
    uploaded_by = models.ForeignKey(
        User, models.SET_NULL, db_column="uploaded_by", null=True, blank=True
    )
    created_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "document_versions"


class Assignment(models.Model):
    title = models.TextField()
    subject = models.TextField(default="")
    course_code = models.TextField(default="")
    semester = models.TextField(default="")
    description = models.TextField(default="")
    instructions = models.TextField(default="")
    deadline = models.TextField(null=True, blank=True)
    max_marks = models.TextField(default="")
    material_type = models.TextField(default="assignment")
    category = models.ForeignKey(
        Category, models.SET_NULL, db_column="category_id", null=True, blank=True
    )
    primary_file = models.ForeignKey(
        ManagedFile, models.SET_NULL, db_column="primary_file_id", null=True, blank=True
    )
    is_published = models.IntegerField(default=1)
    created_by = models.ForeignKey(
        User, models.SET_NULL, db_column="created_by", null=True, blank=True
    )
    created_at = models.TextField(blank=True)
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "assignments"


class AssignmentAttachment(models.Model):
    assignment = models.ForeignKey(
        Assignment, models.CASCADE, db_column="assignment_id", related_name="attachments"
    )
    file = models.ForeignKey(ManagedFile, models.CASCADE, db_column="file_id")
    label = models.TextField(default="")
    created_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "assignment_attachments"


class NewsEvent(models.Model):
    title = models.TextField()
    summary = models.TextField(default="")
    content = models.TextField(default="")
    event_type = models.TextField(default="announcement")
    event_date = models.TextField(null=True, blank=True)
    location = models.TextField(default="")
    category = models.ForeignKey(
        Category, models.SET_NULL, db_column="category_id", null=True, blank=True
    )
    image_file = models.ForeignKey(
        ManagedFile,
        models.SET_NULL,
        db_column="image_file_id",
        related_name="news_images",
        null=True,
        blank=True,
    )
    attachment_file = models.ForeignKey(
        ManagedFile,
        models.SET_NULL,
        db_column="attachment_file_id",
        related_name="news_attachments",
        null=True,
        blank=True,
    )
    is_featured = models.IntegerField(default=0)
    is_published = models.IntegerField(default=1)
    created_by = models.ForeignKey(
        User, models.SET_NULL, db_column="created_by", null=True, blank=True
    )
    created_at = models.TextField(blank=True)
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "news_events"


class Committee(models.Model):
    name = models.TextField()
    description = models.TextField(default="")
    chairperson_name = models.TextField(default="")
    members_text = models.TextField(default="")
    meeting_schedule = models.TextField(default="")
    contact_email = models.TextField(default="")
    category = models.ForeignKey(
        Category, models.SET_NULL, db_column="category_id", null=True, blank=True
    )
    document_file = models.ForeignKey(
        ManagedFile, models.SET_NULL, db_column="document_file_id", null=True, blank=True
    )
    is_published = models.IntegerField(default=1)
    display_order = models.IntegerField(default=0)
    created_by = models.ForeignKey(
        User, models.SET_NULL, db_column="created_by", null=True, blank=True
    )
    created_at = models.TextField(blank=True)
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "committees"


class SiteSetting(models.Model):
    setting_key = models.TextField(primary_key=True)
    setting_value = models.TextField(default="")
    setting_type = models.TextField(default="text")
    group_name = models.TextField(default="general")
    label = models.TextField(default="")
    updated_by = models.ForeignKey(
        User, models.SET_NULL, db_column="updated_by", null=True, blank=True
    )
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "site_settings"


class ContactMessage(models.Model):
    name = models.TextField()
    email = models.TextField()
    phone = models.TextField(default="")
    subject = models.TextField(default="")
    message = models.TextField()
    status = models.TextField(default="new")
    admin_notes = models.TextField(default="")
    created_at = models.TextField(blank=True)
    updated_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "contact_messages"


class AuditLog(models.Model):
    user = models.ForeignKey(
        User, models.SET_NULL, db_column="user_id", null=True, blank=True
    )
    action = models.TextField()
    entity_type = models.TextField()
    entity_id = models.IntegerField(null=True, blank=True)
    details = models.TextField(default="")
    ip_address = models.TextField(default="")
    created_at = models.TextField(blank=True)

    class Meta:
        managed = False
        db_table = "audit_logs"
