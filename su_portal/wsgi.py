"""WSGI config for Sanskaram University Portal."""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "su_portal.settings")
application = get_wsgi_application()
