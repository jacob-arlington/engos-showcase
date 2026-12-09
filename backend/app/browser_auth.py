"""Short-lived browser sessions; provider tokens never leave the callback request."""
import hashlib
import json
import re
import time
from functools import lru_cache
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from redis import Redis, RedisError

from app.schemas import Principal
from app.settings import BROWSER_SESSION_EXTENDED, BROWSER_SESSION_TTL_SECONDS, FRONTEND_PUBLIC_URL, REDIS_URL

SESSION_COOKIE = '__Secure-engos_session'
# Extended (dev/test) sessions slide forward on use, rewritten at most once per interval.
SLIDING_RENEWAL_INTERVAL = 3600
LOGIN_COOKIE = '__Secure-engos_login'
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}
PRIVATE_HEADERS = {'Cache-Control': 'no-store, private', 'Referrer-Policy': 'no-referrer'}


@lru_cache(maxsize=1)
def cache():
    return Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=3, socket_connect_timeout=3)


def cache_call(method, *args, **kwargs):
    try:
        return getattr(cache(), method)(*args, **kwargs)
    except RedisError:
        raise HTTPException(status_code=503, detail='Sign-in service is temporarily unavailable.', headers=PRIVATE_HEADERS) from None


def key(kind, value):
    return 'engos:browser:' + kind + ':' + hashlib.sha256(value.encode()).hexdigest()


def session_ttl(token_expires_at):
    """Seconds a new browser session lasts; production never outlives the ID token."""
    remaining = int(token_expires_at) - int(time.time())
    if remaining <= 0:
        return 0
    if BROWSER_SESSION_EXTENDED:
        return BROWSER_SESSION_TTL_SECONDS
    return min(BROWSER_SESSION_TTL_SECONDS, remaining)


def store_session(token, principal, ttl):
    cache_call('set', key('session', token), json.dumps({'principal': principal, 'expires_at': time.time() + ttl}), ex=ttl)


def require_same_origin(request: Request):
    public = urlsplit(FRONTEND_PUBLIC_URL)
    expected = f'{public.scheme}://{public.netloc}'
    if request.headers.get('origin') != expected or request.headers.get('sec-fetch-site') == 'cross-site':
        raise HTTPException(status_code=403, detail='A same-origin browser request is required.', headers=PRIVATE_HEADERS)


def browser_principal(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        raise HTTPException(status_code=401, detail='Browser session expired. Sign in again.', headers=PRIVATE_HEADERS)
    raw = cache_call('get', key('session', token))
    try:
        data = json.loads(raw or '{}')
        if data['expires_at'] <= time.time():
            raise ValueError()
        principal = Principal.model_validate(data['principal'])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=401, detail='Browser session expired. Sign in again.', headers=PRIVATE_HEADERS) from None
    renew_after = min(SLIDING_RENEWAL_INTERVAL, BROWSER_SESSION_TTL_SECONDS // 2)
    if BROWSER_SESSION_EXTENDED and data['expires_at'] - time.time() < BROWSER_SESSION_TTL_SECONDS - renew_after:
        store_session(token, principal.model_dump(), BROWSER_SESSION_TTL_SECONDS)
    if request.method not in SAFE_METHODS:
        require_same_origin(request)
    return principal
