from django.urls import path

from .views import detail, export_audit, progress, retry, source, upload

app_name = "statements"

urlpatterns = [
    path("upload/", upload, name="upload"),
    path("<int:statement_id>/export/<str:export_format>/", export_audit, name="export_audit"),
    path("<int:statement_id>/progress/", progress, name="progress"),
    path("<int:statement_id>/", detail, name="detail"),
    path("<int:statement_id>/source/", source, name="source"),
    path("<int:statement_id>/retry/", retry, name="retry"),
]