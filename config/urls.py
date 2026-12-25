from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from studio import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/csrf/", views.csrf),
    path("api/v1/login/", views.login_view),
    path("api/v1/logout/", views.logout_view),
    path("api/v1/me/", views.me),
    path("api/v1/health/", views.health),
    path("api/v1/dashboard/", views.dashboard),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema")),
    path("api/v1/", include("studio.urls")),
]
