from django.urls import path

from .views import detail, index, retry, subject_detail, create_from_import, review_match

app_name = "investigations"

urlpatterns = [
    path("", index, name="index"),
    path("create/import/<int:batch_id>/", create_from_import, name="create_from_import"),
    path("<int:investigation_id>/", detail, name="detail"),
    path("<int:investigation_id>/subjects/<int:subject_id>/", subject_detail, name="subject"),
    path("<int:investigation_id>/retry/", retry, name="retry"),
    path("<int:investigation_id>/subjects/<int:subject_id>/matches/<int:match_id>/review/", review_match, name="review_match"),
]
