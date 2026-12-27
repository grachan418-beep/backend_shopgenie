import logging

from django.db import InterfaceError, OperationalError, connections
from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)


class DatabaseAvailabilityMiddleware(MiddlewareMixin):
    def process_exception(self, request, exception):
        if not request.path.startswith("/api/") or not isinstance(exception, (OperationalError, InterfaceError)):
            return None
        # Drop failed connections. Never repeat a write with an unknown commit outcome.
        for connection in connections.all(initialized_only=True):
            if not connection.in_atomic_block:
                connection.close()
        logger.warning("Database connection failed during an API request.")
        return JsonResponse(
            {"detail": "The catalogue is temporarily unavailable. Please try again."},
            status=503,
            headers={"Retry-After": "1", "Cache-Control": "no-store"},
        )
