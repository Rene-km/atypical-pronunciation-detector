"""JWT-in-httpOnly-cookie authentication for DRF."""
import datetime

import jwt
from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import User

JWT_ALGORITHM = "HS256"


def issue_token(user: User) -> str:
    """Create a signed, short-lived JWT for ``user``."""
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "id": user.id,
        "iat": now,
        "exp": now + datetime.timedelta(minutes=settings.JWT_LIFETIME_MINUTES),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=JWT_ALGORITHM)


class CookieJWTAuthentication(BaseAuthentication):
    """Authenticate requests from the ``jwt`` cookie.

    Returns ``None`` (anonymous) when no cookie is present so that
    ``AllowAny`` endpoints keep working; permission classes decide the rest.
    """

    def authenticate(self, request):
        token = request.COOKIES.get(settings.AUTH_COOKIE_NAME)
        if not token:
            return None
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[JWT_ALGORITHM])
        except jwt.ExpiredSignatureError:
            raise AuthenticationFailed("Token expired.")
        except jwt.InvalidTokenError:
            raise AuthenticationFailed("Invalid token.")

        user = User.objects.filter(id=payload.get("id")).first()
        if user is None or not user.is_active:
            raise AuthenticationFailed("User not found.")
        return (user, token)

    def authenticate_header(self, request):
        # Makes DRF answer 401 (not 403) for unauthenticated requests.
        return 'Cookie realm="jwt"'


class CookieJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "atypical_pronunciation.authentication.CookieJWTAuthentication"
    name = "cookieJWT"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "cookie", "name": settings.AUTH_COOKIE_NAME}
