from functools import lru_cache

import httpx
from fastapi import Depends, Header, HTTPException, Request, status
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.schemas import Principal
from app.database import get_db
from app.models import User, WorkspaceMembership
from app.settings import (
    DEV_AUTH_ENABLED,
    DEV_AUTH_PLATFORM_ADMIN_PERSONAS_ENABLED,
    DEV_PLATFORM_ADMIN_USERS,
    OIDC_ISSUER_URL,
    OIDC_JWKS_URL,
    OIDC_AUDIENCE,
)


PLATFORM_ADMIN_REALM_ROLE = "engos-platform-admin"


@lru_cache(maxsize=1)
def _jwks() -> dict:
    response = httpx.get(OIDC_JWKS_URL, timeout=5.0)
    response.raise_for_status()
    return response.json()


def verified_claims(token: str, *, audience: str) -> dict:
    try:
        header = jwt.get_unverified_header(token)
        # The issuer uses RSA signatures; token headers cannot choose the
        # verification algorithm or reinterpret a public key as an HMAC key.
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str) or not header["kid"]:
            raise jwt.InvalidTokenError("Unsupported identity token algorithm or key")
        key = next((item for item in _jwks().get("keys", []) if item.get("kid") == header.get("kid")), None)
        if key is None:
            _jwks.cache_clear()
            key = next((item for item in _jwks().get("keys", []) if item.get("kid") == header.get("kid")), None)
        if key is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid identity token")
        if key.get("kty") != "RSA" or key.get("use", "sig") != "sig" or key.get("alg", "RS256") != "RS256":
            raise jwt.InvalidTokenError("Invalid identity signing key")
        public_key = jwt.PyJWK.from_dict(key, algorithm="RS256").key
        claims = jwt.decode(token, public_key, algorithms=["RS256"], issuer=OIDC_ISSUER_URL,
                            audience=audience, options={"require": ["exp", "iss", "sub", "aud"]})
        if not isinstance(claims['sub'], str) or not claims['sub'].strip() or len(claims['sub']) > 255:
            raise jwt.InvalidTokenError('Missing identity subject')
        return claims
    except HTTPException:
        raise
    except (jwt.PyJWTError, httpx.HTTPError, ValueError, TypeError, KeyError, StopIteration):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid identity token") from None


APPLICATION_ROLES = ('Admin', 'Developer', 'BA / PO', 'QA Engineer', 'QA Lead', 'SDET',
    'DevSecOps', 'Release Manager', 'Eng Manager', 'Stakeholder')


def browser_application_role(db: Session, principal: Principal) -> str:
    """Presentation persona only; each operation still checks scoped membership."""
    user = db.scalar(select(User).where(User.subject == principal.subject))
    if user is None:
        return 'Super Admin' if principal.is_platform_admin else principal.role
    if not user.is_active:
        raise HTTPException(status_code=403, detail='This account is inactive.', headers={'Cache-Control': 'no-store, private'})
    if principal.is_platform_admin:
        # The session endpoint reports platform admins as Super Admin; role-checked requests must agree.
        return 'Super Admin'
    roles = set(db.scalars(select(WorkspaceMembership.role).where(WorkspaceMembership.user_id == user.id)))
    return next((value for value in APPLICATION_ROLES if value in roles), principal.role)


def principal_from_claims(claims: dict) -> Principal:
    email = claims.get('email')
    if email is not None and (not isinstance(email, str) or len(email) > 320):
        raise HTTPException(status_code=401, detail='Invalid identity token')
    realm_access = claims.get("realm_access")
    realm_roles = realm_access.get("roles", []) if isinstance(realm_access, dict) else []
    if not isinstance(realm_roles, list):
        realm_roles = []
    claimed_role = claims.get("role")
    if claimed_role not in APPLICATION_ROLES:
        claimed_role = None
    role = claimed_role or next((value for value in APPLICATION_ROLES if value in realm_roles), 'Stakeholder')
    return Principal(
        subject=str(claims.get("sub", "")),
        display_name=str(claims.get("name") or claims.get("preferred_username") or "EngOS user")[:160],
        email=email, email_verified=claims.get("email_verified") is True,
        role=str(role), is_platform_admin=PLATFORM_ADMIN_REALM_ROLE in realm_roles,
    )


def current_principal(
    authorization: str | None = Header(default=None),
    x_dev_user: str | None = Header(default=None),
    x_dev_role: str | None = Header(default=None),
    request: Request = None,
    db: Session = Depends(get_db),
) -> Principal:
    def active(principal):
        if request is not None and db.scalar(select(User.is_active).where(User.subject == principal.subject)) is False:
            raise HTTPException(status_code=403, detail='This account is inactive.', headers={'Cache-Control': 'no-store, private'})
        return principal
    if authorization:
        if not authorization.lower().startswith('bearer '):
            raise HTTPException(status_code=401, detail='Invalid identity token')
        return active(principal_from_claims(verified_claims(authorization.split(' ', 1)[1].strip(), audience=OIDC_AUDIENCE)))
    if request is not None:
        from app.browser_auth import browser_principal
        principal = browser_principal(request)
        if principal is not None:
            return active(principal.model_copy(update={'role': browser_application_role(db, principal)}))

    if DEV_AUTH_ENABLED and x_dev_user and x_dev_role:
        normalized_user = x_dev_user.strip().casefold()
        normalized_role = x_dev_role.strip().casefold()
        return active(Principal(
            subject=f"dev:{normalized_user}",
            display_name=x_dev_user.strip()[:160],
            role=x_dev_role,
            is_platform_admin=(
                normalized_user in DEV_PLATFORM_ADMIN_USERS
                or (
                    DEV_AUTH_PLATFORM_ADMIN_PERSONAS_ENABLED
                    and normalized_role in {"admin", "super admin"}
                )
            ),
        ))

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in required")


CurrentPrincipal = Depends(current_principal)
