from django.urls import path

from . import views


urlpatterns = [
    path("departments/", views.department_list, name="department-list"),
    path("departments/create/", views.department_create, name="department-create"),
    path("", views.staff_list, name="staff-list"),
    path("create/", views.staff_create, name="staff-create"),
    path("sync-from-device/", views.staff_sync_from_device, name="staff-sync-from-device"),
    path("archive-bulk/", views.staff_bulk_archive, name="staff-bulk-archive"),
    path("<int:staff_id>/archive/", views.staff_archive, name="staff-archive"),
    path("<int:staff_id>/push-to-device/", views.staff_push_to_device, name="staff-push-to-device"),
    path("<int:staff_id>/remote-enroll/", views.staff_remote_enroll, name="staff-remote-enroll"),
]
