
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.views.decorators.cache import never_cache
from django.urls import path, include

from . import legal
from users.token_serializers import CustomTokenObtainPairView, StaffAwareRefreshView


@never_cache
def frontend(request):
    index_file = settings.BASE_DIR / "frontend" / "dist" / "index.html"

    if not index_file.exists():
        raise Http404("Frontend build not found")

    return FileResponse(
        open(index_file, "rb"),
        content_type="text/html"
    )


urlpatterns = [
    path("", frontend, name="home"),
    path("privacy/", legal.privacy, name="privacy"),
    path("terms/", legal.terms, name="terms"),

    path("api/", include("tickets.urls")),
    path("api/", include("users.urls")),

    path("api/token/", CustomTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", StaffAwareRefreshView.as_view(), name="token_refresh"),

    path("admin/", admin.site.urls),
]
