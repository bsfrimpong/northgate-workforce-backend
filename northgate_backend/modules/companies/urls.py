from django.urls import path

from . import views


urlpatterns = [
    path("", views.company_list, name="company-list"),
    path("create/", views.company_create, name="company-create"),
    path("permission-catalog/", views.permission_catalog_view, name="permission-catalog"),
    path("<int:company_id>/status/", views.company_status_update, name="company-status-update"),
    path("<int:company_id>/permission-profiles/", views.permission_profile_list, name="permission-profile-list"),
    path(
        "<int:company_id>/permission-profiles/create/",
        views.permission_profile_create,
        name="permission-profile-create",
    ),
    path("<int:company_id>/memberships/", views.membership_list, name="membership-list"),
    path("<int:company_id>/memberships/create/", views.membership_create, name="membership-create"),
    path(
        "memberships/<int:membership_id>/permissions/update/",
        views.membership_permissions_update,
        name="membership-permissions-update",
    ),
    path("<int:company_id>/support-tickets/", views.support_ticket_list, name="support-ticket-list"),
    path("<int:company_id>/support-tickets/create/", views.support_ticket_create, name="support-ticket-create"),
]
