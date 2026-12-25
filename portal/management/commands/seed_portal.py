"""Idempotent database initializer for default settings and categories."""

from django.core.management.base import BaseCommand
from django.db import transaction
from portal.apps import ensure_schema
from portal.helpers import utc_now_str
from portal.models import Category, Person, SiteSetting

DEFAULT_SETTINGS = [
    ("university_name", "Sanskaram University", "text", "branding", "University Name"),
    ("school_name", "School of Engineering & Technology", "text", "branding", "School / Department Name"),
    ("powered_by_label", "Powered By", "text", "branding", "Powered By Label"),
    ("contact_email", "info@example.com", "email", "contact", "Contact Email"),
    ("contact_phone", "+911234567890", "phone", "contact", "Contact Phone"),
    ("contact_address", "Sanskaram University, Jhajjar, Haryana", "text", "contact", "Campus Address"),
    ("accessibility_note", "This portal supports keyboard navigation, adjustable text size, high-contrast mode, and screen-reader-friendly headings and labels.", "textarea", "contact", "Accessibility Statement"),
    ("hero_title", "Engineering and Technology", "text", "hero", "Hero Heading"),
    ("hero_subtitle", "Shaping Engineers,\nAdvancing Innovations", "textarea", "hero", "Hero Subtitle"),
    ("about_title", "About the Department", "text", "about", "About Section Heading"),
    ("about_paragraph_1", "The School of Engineering and Technology encourages students to develop technical knowledge, practical skills, and creativity.", "textarea", "about", "About Paragraph 1"),
    ("about_paragraph_2", "Our department promotes innovation, teamwork, research, and real-world learning.", "textarea", "about", "About Paragraph 2"),
    ("dean_section_title", "Message from the Dean / HOD", "text", "people", "Dean Section Heading"),
    ("academics_card_text", "Explore courses and academic programmes.", "text", "cards", "Academics Card Text"),
    ("news_card_text", "Discover announcements, workshops, and events.", "text", "cards", "News & Events Card Text"),
    ("committee_card_text", "Learn about committees and student activities.", "text", "cards", "Committee Card Text"),
    ("footer_note", "Designed for desktop, tablet, and mobile.", "text", "footer", "Footer Note"),
]

DEFAULT_CATEGORIES = [
    ("people", "Leadership", "leadership", "Dean, HOD, and administrative leaders", 1),
    ("people", "Faculty", "faculty", "Professors and teaching staff", 2),
    ("people", "Research Staff", "research-staff", "Research fellows and scholars", 3),
    ("people", "Technical Staff", "technical-staff", "Lab engineers and support staff", 4),
    ("document", "Syllabus & Curriculum", "syllabus-curriculum", "Official programme syllabi and course structures", 1),
    ("document", "Notices & Circulars", "notices-circulars", "Departmental notices and academic circulars", 2),
    ("document", "Handbooks & Guidelines", "handbooks-guidelines", "Student handbooks, policies, and manuals", 3),
    ("document", "Research & Publications", "research-publications", "Faculty and student research documents", 4),
    ("assignment", "Course Assignments", "course-assignments", "Graded homework and coursework", 1),
    ("assignment", "Lab Manuals", "lab-manuals", "Practical laboratory exercises and guides", 2),
    ("assignment", "Lecture Notes", "lecture-notes", "Study notes and reference slides", 3),
    ("assignment", "Question Papers", "question-papers", "Previous semester examination papers", 4),
    ("news", "Announcements", "announcements", "General notices and updates", 1),
    ("news", "Workshops & Seminars", "workshops-seminars", "Technical sessions and guest lectures", 2),
    ("news", "Events", "events", "Competitions, fests, and departmental events", 3),
    ("committee", "Academic Committees", "academic-committees", "Board of studies and curriculum panels", 1),
    ("committee", "Student Clubs", "student-clubs", "Student societies and technical chapters", 2),
]


class Command(BaseCommand):
    help = "Ensure SQLite schema exists and seed default site settings/categories (idempotent)."

    def handle(self, *args, **options):
        ensure_schema()
        now = utc_now_str()
        with transaction.atomic():
            for key, val, stype, grp, label in DEFAULT_SETTINGS:
                SiteSetting.objects.get_or_create(
                    setting_key=key,
                    defaults={
                        "setting_value": val,
                        "setting_type": stype,
                        "group_name": grp,
                        "label": label,
                        "updated_at": now,
                    },
                )
            for scope, name, slug, desc, order in DEFAULT_CATEGORIES:
                Category.objects.get_or_create(
                    scope=scope,
                    slug=slug,
                    defaults={
                        "name": name,
                        "description": desc,
                        "sort_order": order,
                        "is_active": 1,
                        "created_at": now,
                        "updated_at": now,
                    },
                )
        if Person.objects.count() == 0:
            lead = Category.objects.filter(scope="people", slug="leadership").first()
            Person.objects.create(
                full_name="Prof. (Name)",
                designation="Dean, Engineering & Technology",
                department="School of Engineering & Technology",
                category_id=lead.id if lead else None,
                bio="Edit this profile in the Admin Dashboard to add the Dean's name, photo, qualifications, and contact details.",
                message="Welcome to the School of Engineering and Technology. Our mission is to encourage curiosity, technical excellence, and responsible innovation.",
                email="info@example.com",
                is_featured_dean=1,
                display_order=1,
                is_published=1,
                created_at=now,
                updated_at=now,
            )
        self.stdout.write(self.style.SUCCESS("Database initialized with default settings and categories."))
