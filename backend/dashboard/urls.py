from django.urls import path

from .views import health, index

app_name = "dashboard"

urlpatterns = [
    path("health.json", health, name="health"),
    path("", index, name="index"),
]
