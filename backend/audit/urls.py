from django.urls import path

from .views import audit_index

app_name = "audit"

urlpatterns = [
    path("", audit_index, name="index"),
]
