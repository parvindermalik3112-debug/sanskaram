"""URL routing preserving exact parity with the existing frontend & admin dashboard."""

from django.urls import path, re_path
from portal.views import (
    assignment_views,
    auth_views,
    category_views,
    committee_views,
    contact_views,
    document_views,
    file_views,
    news_views,
    people_views,
    search_views,
    settings_views,
    static_views,
)

urlpatterns = [
    # Health & public summary
    path("api/health", static_views.health_view),
    path("api/public-summary", static_views.public_summary_view),
    # Auth
    path("api/auth/login", auth_views.login_view),
    path("api/auth/logout", auth_views.logout_view),
    path("api/auth/me", auth_views.me_view),
    path("api/auth/change-password", auth_views.change_password_view),
    path("api/auth/users", auth_views.users_list_create_view),
    path("api/auth/users/<int:user_id>", auth_views.user_delete_view),
    # Files
    path("api/files", file_views.files_list_view),
    path("api/files/image", file_views.upload_image_view),
    path("api/files/<int:file_id>", file_views.serve_file_view),
    # Categories
    path("api/categories", category_views.categories_list_create_view),
    path("api/categories/<int:cat_id>", category_views.category_detail_view),
    # People
    path("api/people", people_views.people_list_create_view),
    path("api/people/<int:person_id>", people_views.person_detail_view),
    # Documents / PDFs
    path("api/documents", document_views.documents_list_create_view),
    path("api/documents/<int:doc_id>", document_views.document_detail_view),
    # Assignments
    path("api/assignments", assignment_views.assignments_list_create_view),
    path("api/assignments/<int:assignment_id>", assignment_views.assignment_detail_view),
    path(
        "api/assignments/<int:assignment_id>/attachments/<int:attachment_id>",
        assignment_views.assignment_attachment_delete_view,
    ),
    # News & Events
    path("api/news", news_views.news_list_create_view),
    path("api/news/<int:news_id>", news_views.news_detail_view),
    # Committees
    path("api/committees", committee_views.committees_list_create_view),
    path("api/committees/<int:comm_id>", committee_views.committee_detail_view),
    # Settings & Branding Images
    path("api/settings", settings_views.settings_view),
    path("api/settings/image/<str:key>", settings_views.settings_image_upload_view),
    # Contacts
    path("api/contacts", contact_views.contacts_list_create_view),
    path("api/contacts/<int:msg_id>", contact_views.contact_detail_view),
    # Search & Admin Stats
    path("api/search", search_views.global_search_view),
    path("api/search/stats", search_views.dashboard_stats_view),
    # Catch-all 404 for unknown API paths
    re_path(r"^api/(?P<_path>.*)$", static_views.api_not_found_view),
    # Safe allowlisted public frontend assets
    path("", static_views.home_html_view),
    path("home.html", static_views.home_html_view),
    path("homestyl.css", static_views.home_css_view),
    path("homes.js", static_views.home_js_view),
    path("script.js", static_views.home_js_view),
    re_path(r"^images/(?P<filename>.+)$", static_views.images_static_view),
    # Existing Admin Dashboard UI (unchanged design!)
    path("admin", static_views.admin_index_view),
    path("admin/", static_views.admin_index_view),
    re_path(r"^admin/(?P<filename>.+)$", static_views.admin_static_view),
]
