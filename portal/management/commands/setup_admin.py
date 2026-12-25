"""Create or update an admin user securely from env vars or CLI flags."""

import os
from getpass import getpass
from django.core.management.base import BaseCommand, CommandError
from portal.apps import ensure_schema
from portal.auth_utils import hash_password
from portal.helpers import is_valid_email, utc_now_str
from portal.models import User


class Command(BaseCommand):
    help = "Create or update a Sanskaram Portal admin account (never hardcodes production passwords)."

    def add_arguments(self, parser):
        parser.add_argument("--name", default=os.getenv("ADMIN_NAME", ""))
        parser.add_argument("--email", default=os.getenv("ADMIN_EMAIL", ""))
        parser.add_argument("--password", default=os.getenv("ADMIN_PASSWORD", ""))
        parser.add_argument("--role", default=os.getenv("ADMIN_ROLE", "superadmin"))

    def handle(self, *args, **options):
        ensure_schema()

        name = (options["name"] or input("Admin full name: ").strip()) or "Site Administrator"
        email = (options["email"] or input("Admin email: ").strip()).lower()
        password = options["password"] or getpass("Admin password (min 8 characters): ")
        role = options["role"] if options["role"] in ("superadmin", "admin", "editor") else "superadmin"

        if not is_valid_email(email):
            raise CommandError("A valid email address is required.")
        if len(password) < 8:
            raise CommandError("Password must be at least 8 characters long.")

        pw_hash = hash_password(password)
        now = utc_now_str()
        existing = User.objects.filter(email__iexact=email).first()

        if existing:
            existing.name = name
            existing.password_hash = pw_hash
            existing.role = role
            existing.is_active = 1
            existing.updated_at = now
            existing.save()
            self.stdout.write(self.style.SUCCESS(f"Updated existing admin account: {email} (role: {role})"))
        else:
            User.objects.create(
                name=name,
                email=email,
                password_hash=pw_hash,
                role=role,
                is_active=1,
                created_at=now,
                updated_at=now,
            )
            self.stdout.write(self.style.SUCCESS(f"Created admin account: {email} (role: {role})"))
