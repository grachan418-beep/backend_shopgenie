from django.urls import path
from .access_views import WorkerViewSet

worker_list = WorkerViewSet.as_view({"get": "list", "post": "create"})
worker_detail = WorkerViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"})
worker_regenerate_code = WorkerViewSet.as_view({"post": "regenerate_code"})

urlpatterns = [
    path("", worker_list, name="worker-list"),
    path("<int:pk>/", worker_detail, name="worker-detail"),
    path("<int:pk>/regenerate-code/", worker_regenerate_code, name="worker-regenerate-code"),
]
