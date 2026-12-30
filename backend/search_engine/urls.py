from django.urls import path

from .views import search, suggestions

app_name = "search"

urlpatterns = [
    path("", search, name="index"),
    path("suggestions/", suggestions, name="suggestions"),
]