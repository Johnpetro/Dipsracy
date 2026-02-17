from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views

from django.conf import settings
from django.conf.urls.static import static


urlpatterns = [
    path("admin/", admin.site.urls),

    # Core app
    path("", include("core.urls")),

    # Login
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="registration/login.html"),
        name="login"
    ),

    # Logout (POST recommended)
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
]


# -------------------------------------------------
# MEDIA FILES (for attachments in development)
# -------------------------------------------------
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
