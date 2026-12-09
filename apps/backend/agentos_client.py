"""Narrow, server-only AgentOS 3.1.8 adapter. No raw upstream responses cross the BFF."""
from dataclasses import dataclass, field
from urllib.parse import urlsplit
import os
import asyncio
import re
import secrets
import time

import httpx
import jwt

AGENT_ID = 'finanzas-ai'
AUDIENCE = 'finanzas-agentos-private'
ISSUER = 'finanzas-backend'
SCOPES = ['agents:finanzas-ai:read', 'sessions:read', 'sessions:write']
RUN_SCOPES = ['agents:finanzas-ai:read','agents:finanzas-ai:run']
PRIVATE_CONTRACT = {'agno_version': '3.1.8', 'user_isolation': True, 'browser_access': False,
                    'physical_delete': False, 'security_revision': '4.0'}

class AgentOSUnavailable(Exception):
    """Public handlers always replace this with a constant message."""

class AgentOSNotSent(AgentOSUnavailable):
    """Creation failed during preflight: no POST was attempted."""

class AgentOSMissing(Exception):
    pass

@dataclass(frozen=True)
class InternalSettings:
    base_url: str = 'http://127.0.0.1:7777'
    signing_key: str = field(default='', repr=False)

    def __post_init__(self):
        value = urlsplit(self.base_url)
        if (value.scheme != 'http' or value.hostname != '127.0.0.1' or not value.port
                or value.path or value.query or value.fragment or value.username or value.password):
            raise ValueError('Internal AgentOS must use an exact numeric loopback HTTP origin')
        if len(self.signing_key.encode()) < 32 or '\n' in self.signing_key:
            raise ValueError('AGENTOS_SIGNING_KEY must contain at least 32 bytes')

    @classmethod
    def from_env(cls):
        return cls(base_url=os.getenv('AGENTOS_INTERNAL_URL', 'http://127.0.0.1:7777'),
                   signing_key=os.getenv('AGENTOS_SIGNING_KEY', ''))


def token_for(key, owner_id, *, run=False):
    if not re.fullmatch('[0-9a-f]{32}', owner_id):
        raise AgentOSUnavailable()
    now = int(time.time())
    return jwt.encode({'sub': owner_id, 'aud': AUDIENCE, 'iss': ISSUER,
                       'iat': now, 'nbf': now, 'exp': now + 60,
                       'jti': secrets.token_hex(16), 'scopes': RUN_SCOPES if run else SCOPES}, key, algorithm='HS256')


class AgentOSClient:
    def __init__(self, settings, *, transport=None):
        self.settings = settings
        self.http = httpx.AsyncClient(base_url=settings.base_url, timeout=httpx.Timeout(10, connect=2),
                                      follow_redirects=False, trust_env=False, transport=transport)

    async def close(self):
        await self.http.aclose()

    async def _request(self, method, path, owner_id, *, params=None, body=None, headers=None):
        try:
            async with asyncio.timeout(15):
                return await self._send(method,path,owner_id,params=params,body=body,headers=headers)
        except TimeoutError:
            raise AgentOSUnavailable() from None

    async def _send(self, method, path, owner_id, *, params=None, body=None, headers=None):
        auth = {'Authorization': 'Bearer ' + token_for(self.settings.signing_key, owner_id)}
        if headers:
            auth.update(headers)
        try:
            # Bound response size before decoding. Never log URL/body/headers or upstream exceptions.
            async with self.http.stream(method, path, params=params, json=body, headers=auth) as response:
                if response.status_code == 404:
                    raise AgentOSMissing()
                if response.status_code not in (200, 201):
                    raise AgentOSUnavailable()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 2_000_000:
                        raise AgentOSUnavailable()
                import json
                return json.loads(data)
        except (httpx.HTTPError, ValueError, TypeError, RecursionError):
            raise AgentOSUnavailable() from None

    async def ready(self, owner_id):
        try:
            contract = await self._request('GET', '/internal/contract', owner_id)
        except AgentOSMissing:
            raise AgentOSUnavailable() from None
        if contract != PRIVATE_CONTRACT:
            raise AgentOSUnavailable()

    async def agent(self, owner_id):
        await self.ready(owner_id)
        result = await self._request('GET', '/agents/' + AGENT_ID, owner_id)
        if not isinstance(result, dict) or result.get('id') != AGENT_ID:
            raise AgentOSUnavailable()
        # Agent metadata includes prompts/tools/db identifiers: none are forwarded.
        return {'id': AGENT_ID, 'name': 'Finanzas AI'}

    def validate_session(self, result, session_id, owner_id):
        if (not isinstance(result, dict) or result.get('session_id') != session_id
                or result.get('agent_session_id') != session_id or result.get('agent_id') != AGENT_ID
                or result.get('user_id') != owner_id):
            raise AgentOSUnavailable()
        name = result.get('session_name')
        if not isinstance(name, str) or not 1 <= len(name) <= 120 or any(ord(c) < 32 for c in name):
            raise AgentOSUnavailable()
        # Only visible user/assistant text, never system prompts, tool internals or model metadata.
        messages = []
        history = result.get('chat_history') or []
        if not isinstance(history, list):
            raise AgentOSUnavailable()
        for message in history:
            if not isinstance(message, dict):
                raise AgentOSUnavailable()
            if message.get('role') in ('user', 'assistant') and isinstance(message.get('content'), str):
                messages.append({'role': message['role'], 'content': message['content']})
        return {'session_id': session_id, 'agent_id': AGENT_ID, 'name': name, 'messages': messages}

    async def create(self, session_id, owner_id, name):
        try:
            await self.agent(owner_id)
        except (AgentOSUnavailable, AgentOSMissing):
            raise AgentOSNotSent() from None
        result = await self._request('POST', '/sessions', owner_id, params={'type': 'agent'},
                                     body={'session_id': session_id, 'agent_id': AGENT_ID,
                                           'user_id': owner_id, 'session_name': name})
        return self.validate_session(result, session_id, owner_id)

    async def get(self, session_id, owner_id):
        await self.ready(owner_id)
        result = await self._request('GET', '/sessions/' + session_id, owner_id,
                                     params={'type': 'agent', 'user_id': owner_id})
        return self.validate_session(result, session_id, owner_id)

    async def rename(self, session_id, owner_id, name):
        # Check remote identity before any mutation; JWT scopes the mutation again in Agno.
        await self.get(session_id, owner_id)
        result = await self._request('POST', '/sessions/' + session_id + '/rename', owner_id,
                                     params={'type': 'agent', 'user_id': owner_id}, body={'session_name': name})
        return self.validate_session(result, session_id, owner_id)


class DisabledAgentOS:
    """Auth stays available without internal configuration; conversations fail closed."""
    async def close(self):
        pass
    async def agent(self, *args):
        raise AgentOSUnavailable()
    create = get = rename = agent
