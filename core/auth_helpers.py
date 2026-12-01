from django.contrib.auth.models import User
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner

ADMIN_COOKIE_NAME = 'bookiffy_admin_token'
ADMIN_COOKIE_MAX_AGE = 60 * 60 * 24 * 7  # 7 days

_signer = TimestampSigner(salt='bookiffy-admin-portal-session')


def set_admin_session_cookie(response, user):
    """Set an independent signed HttpOnly cookie for the Admin Portal so it never collides with customer sessions."""
    payload = f'{user.pk}:{user.get_session_auth_hash()}'
    token = _signer.sign(payload)
    response.set_cookie(
        ADMIN_COOKIE_NAME,
        token,
        max_age=ADMIN_COOKIE_MAX_AGE,
        httponly=True,
        samesite='Lax',
    )
    return response


def clear_admin_session_cookie(response):
    response.delete_cookie(ADMIN_COOKIE_NAME)
    return response


def get_admin_user(request):
    """
    Resolve the authenticated Admin Portal staff/superuser independently of customer sessions.
    1) Checks the dedicated signed admin cookie first (allows customer + admin simultaneously in tabs).
    2) Falls back to Django request.user if it is an active staff user (keeps standard auth/tests working).
    """
    token = request.COOKIES.get(ADMIN_COOKIE_NAME)
    if token:
        try:
            raw = _signer.unsign(token, max_age=ADMIN_COOKIE_MAX_AGE)
            uid_str, auth_hash = raw.split(':', 1)
            user = User.objects.filter(pk=int(uid_str), is_active=True, is_staff=True).first()
            if user and user.get_session_auth_hash() == auth_hash:
                return user
        except (BadSignature, SignatureExpired, ValueError):
            pass

    if getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_staff:
        return request.user

    return None
