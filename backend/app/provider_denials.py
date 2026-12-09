"""Fixed operator guidance for recognized OpenCode policy denials; never echo upstream text."""
import httpx


def provider_denial(response:httpx.Response)->tuple[str,str]|None:
    if response.status_code!=403 or response.request.url.host!='opencode.ai' or len(response.content)>32768:
        return None
    try:payload=response.json()
    except ValueError:return None
    if not isinstance(payload,dict):return None
    error=payload.get('error',payload)
    if isinstance(error,dict):
        code=error.get('code') or error.get('type') or error.get('name')
        message=error.get('message','')
    else:code=None;message=error
    message=message.casefold() if isinstance(message,str) else ''
    if 'active opencode go subscription is required' in message or 'opencode go subscription required' in message:
        return ('provider_subscription_required','The provider reports no active OpenCode Go entitlement for this configuration. Ask an EngOS platform operator to check the existing provider account and selected workspace. No subscription or billing setting was changed.')
    if code in {'RegionError','Account.RegionUnavailable'}:
        return ('provider_region_restricted','The configured model is blocked by the provider data-region policy. Ask an EngOS platform operator to review the provider privacy settings. No data region was changed automatically.')
    return None
