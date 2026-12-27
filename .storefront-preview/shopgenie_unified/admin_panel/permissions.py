from rest_framework.permissions import BasePermission


class IsDeveloper(BasePermission):
    """Allow access only to DEVELOPER-role users.

    The role is read from the database on every request — the token claim
    is intentionally NOT trusted for the role check. This means revoking
    a developer account immediately takes effect without waiting for the
    token to expire.
    """

    message = "Access restricted to developer accounts."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        # Always re-fetch role from DB; never trust the token claim alone.
        # request.user is already populated from DB by WorkerJWTAuthentication,
        # so user.role reflects the current database value.
        return user.role == "DEVELOPER"
