from django.http import JsonResponse
from django.urls import include, path

from northgate_backend.modules.core.views import company_register_view, login_view, logout_view, session_context
from northgate_backend.modules.companies.models import Company
from northgate_backend.modules.devices.models import AttendanceDevice
from northgate_backend.modules.locations.models import Location


def api_root(_request):
    return JsonResponse(
        {
            "product": "NorthGate Workforce",
            "modules": [
                "overview",
                "devices",
                "locations",
                "staff",
                "attendance",
                "payroll",
                "appraisals",
            ],
        }
    )


def bootstrap_summary(_request):
    return JsonResponse(
        {
            "companies": Company.objects.count(),
            "locations": Location.objects.count(),
            "devices": AttendanceDevice.objects.count(),
        }
    )


urlpatterns = [
    path("", api_root, name="api-root"),
    path("auth/login/", login_view, name="auth-login"),
    path("auth/logout/", logout_view, name="auth-logout"),
    path("auth/register-company/", company_register_view, name="auth-register-company"),
    path("session/context/", session_context, name="session-context"),
    path("bootstrap-summary/", bootstrap_summary, name="bootstrap-summary"),
    path("companies/", include("northgate_backend.modules.companies.urls")),
    path("devices/", include("northgate_backend.modules.devices.urls")),
    path("staff/", include("northgate_backend.modules.staff.urls")),
    path("attendance/", include("northgate_backend.modules.attendance.urls")),
]
