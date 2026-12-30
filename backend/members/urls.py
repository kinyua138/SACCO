from django.urls import path

from .views import import_detail, import_upload, profile, update_verification

app_name = "members"

urlpatterns = [
	path("import/", import_upload, name="import_upload"),
	path("imports/<int:batch_id>/", import_detail, name="import_detail"),
	path("<int:member_id>/", profile, name="profile"),
	path("<int:member_id>/verification/", update_verification, name="update_verification"),
]