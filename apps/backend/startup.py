"""Fail-closed startup checks shared by the unique local launcher and BFF."""
import os
import jwt
from .agentos_client import AgentOSClient, InternalSettings, token_for, SCOPES

class UnsafeStartup(RuntimeError):
    pass


def require_safe_launcher():
    if os.getenv('FINANZAS_SAFE_LAUNCH') != '1':
        raise UnsafeStartup('Use only: .venv/bin/python scripts/start_finanzas.py')


async def verify_private_startup(adapter=None):
    own = adapter is None
    if own:
        settings = InternalSettings.from_env()
        if settings.base_url != 'http://127.0.0.1:7777':
            raise UnsafeStartup('Only the protected 127.0.0.1:7777 entry point is supported')
        adapter = AgentOSClient(settings)
    try:
        owner = '0' * 32  # Probe identity is never used to create users, sessions or runs.
        await adapter.ready(owner)
        token = token_for(adapter.settings.signing_key, owner)
        claims = jwt.decode(token, options={'verify_signature':False})
        probes = [({},401)]
        missing_exp = dict(claims); missing_exp.pop('exp')
        admin = dict(claims); admin['scopes'] = SCOPES + ['agent_os:admin']
        probes += [({'Authorization':'Bearer '+jwt.encode(missing_exp,adapter.settings.signing_key,algorithm='HS256')},401),
                   ({'Authorization':'Bearer '+jwt.encode(admin,adapter.settings.signing_key,algorithm='HS256')},403),
                   ({'Authorization':'Bearer '+token,'Origin':'https://localhost:8443'},403)]
        for headers, expected in probes:
            response = await adapter.http.get('/sessions', params={'type':'startup-invalid-type'}, headers=headers)
            if response.status_code != expected:
                raise UnsafeStartup('AgentOS does not enforce the required authentication policy')
        limited = dict(claims); limited['scopes'] = ['sessions:read']
        response = await adapter.http.get('/agents/finanzas-ai', headers={'Authorization':'Bearer '+jwt.encode(limited,adapter.settings.signing_key,algorithm='HS256')})
        if response.status_code != 403:
            raise UnsafeStartup('AgentOS permissions are not enforced')
    except Exception:
        raise UnsafeStartup('Private AgentOS startup verification failed; no fallback is permitted') from None
    finally:
        if own:
            await adapter.close()
