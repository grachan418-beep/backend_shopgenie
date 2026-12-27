from .flutter_serializers import FlutterInvoiceSerializer
from .views import InvoiceViewSet


class FlutterInvoiceViewSet(InvoiceViewSet):
    create_serializer = FlutterInvoiceSerializer
