from django.urls import path

from .views import report_export, reports_index

app_name = "reports"

urlpatterns = [
    path("", reports_index, name="index"),
    path("export/<str:format>/", report_export, name="export"),
]
