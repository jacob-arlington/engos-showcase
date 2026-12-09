import base64
import hashlib
import json
import re
import secrets
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.auth import browser_application_role, principal_from_claims, verified_claims
from app import browser_auth
from app.browser_auth import (LOGIN_COOKIE, SESSION_COOKIE, PRIVATE_HEADERS, browser_principal, cache_call, key,
    require_same_origin, session_ttl, store_session)
from app.database import get_db
from app.models import User, WorkspaceMembership
from app.settings import DEV_AUTH_ENABLED, FRONTEND_PUBLIC_URL, OIDC_BROWSER_CLIENT_ID, OIDC_ISSUER_URL, OIDC_TOKEN_URL

router = APIRouter(prefix='/api/auth')
MAX_LOGIN_ATTEMPTS = 8


def login_cookie_name(state):
    return LOGIN_COOKIE + '_' + hashlib.sha256(state.encode()).hexdigest()


def private(response):
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response


def destination(path):
    return FRONTEND_PUBLIC_URL.rstrip('/') + path


@router.get('/complete')
def completion_page():
    return HTMLResponse(Path(__file__).with_name('session-complete.html').read_text(encoding='utf-8'), headers={
        **PRIVATE_HEADERS, 'X-Frame-Options': 'DENY', 'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
    })


@router.get('/login')
def login(request: Request, return_to: str = '#/', popup_nonce: str = ''):
    if urlsplit(FRONTEND_PUBLIC_URL).scheme != 'https' or urlsplit(OIDC_ISSUER_URL).scheme != 'https':
        raise HTTPException(status_code=503, detail='HTTPS browser sign-in is not configured.', headers=PRIVATE_HEADERS)
    if len(return_to) > 512 or not re.fullmatch(r'#/[-A-Za-z0-9_./?=&%]*', return_to):
        raise HTTPException(status_code=422, detail='Invalid sign-in return path.', headers=PRIVATE_HEADERS)
    if popup_nonce and not re.fullmatch(r'[A-Za-z0-9-]{16,80}', popup_nonce):
        raise HTTPException(status_code=422, detail='Invalid sign-in window.', headers=PRIVATE_HEADERS)
    if sum(bool(re.fullmatch(re.escape(LOGIN_COOKIE) + r'_[a-f0-9]{64}', name)) for name in request.cookies) >= MAX_LOGIN_ATTEMPTS:
        raise HTTPException(status_code=429, detail='Too many pending sign-in windows. Complete one or wait five minutes before trying again.', headers=PRIVATE_HEADERS)
    state, binding, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(4))
    cache_call('set', key('login', state), json.dumps({'binding': key('binding', binding),
        'verifier': verifier, 'nonce': nonce, 'return_to': return_to, 'popup_nonce': popup_nonce}), ex=300)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    query = urlencode({'client_id': OIDC_BROWSER_CLIENT_ID, 'response_type': 'code', 'scope': 'openid profile email',
        'redirect_uri': destination('/api/auth/callback'), 'state': state, 'nonce': nonce,
        'code_challenge': challenge, 'code_challenge_method': 'S256'})
    response = private(RedirectResponse(OIDC_ISSUER_URL.rstrip('/') + '/protocol/openid-connect/auth?' + query, status_code=303))
    response.set_cookie(login_cookie_name(state), binding, max_age=300, secure=True, httponly=True, samesite='lax', path='/api/auth')
    return response


@router.get('/callback')
def callback(request: Request, state: str = '', code: str = '', error: str = ''):
    # Do not return provider errors, authorization codes or tokens in diagnostics or redirects.
    response = private(RedirectResponse(destination('/#/signin-failed'), status_code=303))
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}', state):
        return response
    cookie_name = login_cookie_name(state)
    if cookie_name not in request.cookies:
        cookie_name = LOGIN_COOKIE  # Finish matching five-minute attempts already in flight during rollout.
    binding = request.cookies.get(cookie_name, '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}', binding):
        return response
    raw = cache_call('getdel', key('login', state))
    try:
        pending = json.loads(raw or '{}')
        if not secrets.compare_digest(pending['binding'], key('binding', binding)):
            return response
        response.delete_cookie(cookie_name, path='/api/auth', secure=True, httponly=True, samesite='lax')
        popup_nonce = pending.get('popup_nonce', '')
        if popup_nonce:
            response.headers['location'] = destination('/api/auth/complete#' + urlencode({'nonce': popup_nonce, 'status': 'error'}))
        if error or not code or len(code) > 4096:
            return response
        result = httpx.post(OIDC_TOKEN_URL, data={'grant_type': 'authorization_code', 'client_id': OIDC_BROWSER_CLIENT_ID,
            'redirect_uri': destination('/api/auth/callback'), 'code': code, 'code_verifier': pending['verifier']}, timeout=10)
        result.raise_for_status()
        claims = verified_claims(result.json()['id_token'], audience=OIDC_BROWSER_CLIENT_ID)
        if claims.get('azp', OIDC_BROWSER_CLIENT_ID) != OIDC_BROWSER_CLIENT_ID or (
            isinstance(claims['aud'], list) and len(claims['aud']) > 1 and 'azp' not in claims):
            return response
        if not secrets.compare_digest(str(claims.get('nonce', '')), pending['nonce']):
            return response
        # This is an application login, not an API bearer grant. Only the ID token is consumed.
        principal = principal_from_claims(claims)
        ttl = session_ttl(claims['exp'])
        if ttl <= 0:
            return response
        token = secrets.token_urlsafe(32)
        store_session(token, principal.model_dump(), ttl)
        previous = request.cookies.get(SESSION_COOKIE)
        if previous:
            cache_call('delete', key('session', previous))
        response.headers['location'] = (destination('/api/auth/complete#' + urlencode({'nonce': popup_nonce, 'status': 'complete'}))
            if popup_nonce else destination('/' + pending['return_to']))
        response.set_cookie(SESSION_COOKIE, token, max_age=ttl, secure=True, httponly=True, samesite='lax', path='/api')
    except (ValueError, KeyError, TypeError, httpx.HTTPError, HTTPException):
        # Fail closed; a provider/store failure never falls back to a dev identity.
        return response
    return response


@router.get('/session')
def session(request: Request, response: Response, db: Session = Depends(get_db)):
    private(response)
    try:
        principal = browser_principal(request)
    except HTTPException as error:
        if error.status_code != 401:
            raise
        response.delete_cookie(SESSION_COOKIE, path='/api', secure=True, httponly=True, samesite='lax')
        return {'authenticated': False, 'development_enabled': DEV_AUTH_ENABLED, 'session_expired': True}
    if principal is None:
        return {'authenticated': False, 'development_enabled': DEV_AUTH_ENABLED}
    if browser_auth.BROWSER_SESSION_EXTENDED:
        # Keep the cookie in step with the sliding server-side session.
        response.set_cookie(SESSION_COOKIE, request.cookies[SESSION_COOKIE], max_age=browser_auth.BROWSER_SESSION_TTL_SECONDS,
            secure=True, httponly=True, samesite='lax', path='/api')
    role =browser_application_role(db, principal)
    user = db.scalar(select(User).where(User.subject == principal.subject))
    memberships = db.execute(select(WorkspaceMembership.workspace_id, WorkspaceMembership.role).where(
        WorkspaceMembership.user_id == user.id).order_by(WorkspaceMembership.workspace_id)).all() if user else []
    authorization_revision = hashlib.sha256(json.dumps([
        principal.subject, principal.role, principal.is_platform_admin,
        user.role if user else None, [list(row) for row in memberships],
    ], separators=(',', ':')).encode()).hexdigest()
    return {'authenticated': True, 'development_enabled': DEV_AUTH_ENABLED,
        'authorization_revision': authorization_revision,
        'user': {'subject': principal.subject, 'name': principal.display_name, 'role': 'Super Admin' if principal.is_platform_admin else role,
                 'email_verified': principal.email_verified}}


@router.post('/logout')
def logout(request: Request, response: Response):
    require_same_origin(request)
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        cache_call('delete', key('session', token))
    response.delete_cookie(SESSION_COOKIE, path='/api', secure=True, httponly=True, samesite='lax')
    private(response)
    return {'signed_out': True, 'provider_session_retained': True}
