from django.urls import path

from .views import backup_create, backup_download, backup_index, backup_restore

app_name = "backups"

urlpatterns = [
    path("", backup_index, name="index"),
    path("create/", backup_create, name="create"),
    path("<int:backup_id>/download/", backup_download, name="download"),
    path("<int:backup_id>/restore/", backup_restore, name="restore"),
]
