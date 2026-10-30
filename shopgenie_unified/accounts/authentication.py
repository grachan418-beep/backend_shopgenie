from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication


class WorkerJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if user.is_worker:
            token_version = validated_token.get("worker_code_version")
            if (
                not user.is_worker_active
                or token_version is None
                or str(token_version) != str(user.worker_code_version)
            ):
                raise AuthenticationFailed("Shopkeeper access has been revoked. Sign in again.")
        return user
