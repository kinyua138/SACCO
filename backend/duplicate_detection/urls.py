from django.urls import path

from .views import duplicate_index, duplicate_resolve

app_name = "duplicate_detection"

urlpatterns = [
    path("", duplicate_index, name="index"),
    path("<int:candidate_id>/resolve/", duplicate_resolve, name="resolve"),
]
