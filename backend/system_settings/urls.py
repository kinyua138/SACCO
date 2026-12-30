from django.urls import path

from .views import settings_index

app_name = "system_settings"

urlpatterns = [
    path("", settings_index, name="index"),
]
