from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    effective_role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "display_name",
            "role",
            "is_staff",
            "effective_role",
            "date_joined",
        ]
        read_only_fields = ["id", "date_joined", "role", "is_staff", "effective_role"]

    def get_effective_role(self, obj):
        if obj.is_superuser or obj.is_staff:
            return "admin"
        return obj.role


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8, trim_whitespace=False)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)
    role = serializers.ChoiceField(choices=User.Role.choices, default=User.Role.LEARNER)

    class Meta:
        model = User
        fields = ["username", "email", "display_name", "role", "password", "password_confirm"]

    def validate_username(self, value):
        cleaned = value.strip()
        if User.objects.filter(username__iexact=cleaned).exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return cleaned

    def validate_email(self, value):
        normalized = value.strip().lower()
        if User.objects.filter(email__iexact=normalized).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return normalized

    def validate_display_name(self, value):
        return value.strip()

    def validate(self, attrs):
        if attrs["password"] != attrs.pop("password_confirm"):
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        candidate = User(
            username=attrs.get("username", ""),
            email=attrs.get("email", ""),
            display_name=attrs.get("display_name", ""),
        )
        validate_password(attrs["password"], user=candidate)
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        # Public registration can create learner/instructor accounts only.
        # Admin access must be provisioned by a trusted administrator.
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user


class LoginTokenSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        token["username"] = user.username
        token["tv"] = user.token_version
        return token


class SkilloraXTokenRefreshSerializer(TokenRefreshSerializer):
    """Validates server-side token_version and user status during JWT refresh."""

    def validate(self, attrs):
        refresh = self.token_class(attrs["refresh"])
        user_id = refresh.get("user_id")
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist as exc:
            raise AuthenticationFailed("User account no longer exists.") from exc

        if not user.is_active:
            raise AuthenticationFailed("This account is disabled.")

        if refresh.get("tv") != user.token_version:
            raise AuthenticationFailed("Token has been revoked. Please log in again.")

        data = super().validate(attrs)
        # Ensure custom claims remain present on refreshed access and rotated refresh tokens.
        if "access" in data:
            from rest_framework_simplejwt.tokens import AccessToken
            new_access = AccessToken(data["access"])
            new_access["role"] = user.role
            new_access["username"] = user.username
            new_access["tv"] = user.token_version
            data["access"] = str(new_access)
        if "refresh" in data:
            new_refresh = RefreshToken(data["refresh"])
            new_refresh["role"] = user.role
            new_refresh["username"] = user.username
            new_refresh["tv"] = user.token_version
            data["refresh"] = str(new_refresh)
        return data


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        request = self.context.get("request")
        identifier = attrs["username"].strip()
        password = attrs["password"]

        user = authenticate(request=request, username=identifier, password=password)
        matched_user = None
        if not user:
            matched_user = (
                User.objects.filter(email__iexact=identifier).first()
                or User.objects.filter(username__iexact=identifier).first()
            )
            if matched_user:
                user = authenticate(
                    request=request,
                    username=matched_user.username,
                    password=password,
                )

        if not user:
            if matched_user and not matched_user.is_active and matched_user.check_password(password):
                raise serializers.ValidationError("This account is disabled.")
            raise serializers.ValidationError("Invalid username or password.")

        if not user.is_active:
            raise serializers.ValidationError("This account is disabled.")

        attrs["user"] = user
        return attrs


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(required=False, allow_blank=True)
