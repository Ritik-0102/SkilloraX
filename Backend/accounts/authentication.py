from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication


class SkilloraXJWTAuthentication(JWTAuthentication):
    """JWT authentication that validates the user's server-side token version."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        token_version = validated_token.get("tv")
        if token_version is None or token_version != user.token_version:
            raise AuthenticationFailed(
                "Token has been revoked. Please log in again.",
                code="token_revoked",
            )
        return user
