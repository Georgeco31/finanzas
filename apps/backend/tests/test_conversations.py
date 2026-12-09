"""Controlled integration: real Agno 3.1.8 APIs, temporary databases, no model invocation."""
from uuid import uuid4
import logging
import sqlite3

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from apps.backend.auth import Settings, create_app, upgrade_phase3
from apps.backend.agentos_client import (AGENT_ID, AUDIENCE, AgentOSClient, AgentOSUnavailable,
                                         InternalSettings, token_for, PRIVATE_CONTRACT)
from apps.backend.private_agentos import secured_agentos

ORIGIN = 'https://localhost:8443'
BASE = '/api/agents/finanzas-ai/conversations'


def headers(client):
    response = client.get('/api/auth/csrf')
    assert response.status_code == 200
    return {'Origin': ORIGIN, 'X-CSRF-Token': response.json()['csrf_token'], 'Idempotency-Key':str(uuid4())}


def create(client, name='Private conversation'):
    return client.post(BASE, headers=headers(client), json={'name': name})


@pytest.fixture
def environment(tmp_path):
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.models.google import Gemini
    from agno.session.agent import AgentSession
    cfg = InternalSettings(signing_key='test-only-' + 'x' * 40)
    db = SqliteDb(db_file=str(tmp_path / 'agno-test.db'), id='test-only-db')
    # Seed seven ownerless histories through Agno's supported persistence API, never raw schema edits.
    old_ids = [str(uuid4()) for _ in range(7)]
    for index, session_id in enumerate(old_ids):
        db.upsert_session(AgentSession(session_id=session_id, agent_id=AGENT_ID, user_id=None,
                                      session_data={'session_name': f'Legacy {index}'}, created_at=1))
    agent = Agent(id=AGENT_ID, name='Finanzas AI', model=Gemini(id='gemini-3.5-flash-lite'), db=db)
    private = secured_agentos([agent], db, cfg)
    transport = httpx.ASGITransport(app=private)
    client = AgentOSClient(cfg, transport=transport)
    settings = Settings(db_path=tmp_path / 'app.db', origin=ORIGIN, rate_limit=1000)
    app = create_app(settings, agentos_client=client)
    with TestClient(private, base_url=cfg.base_url, client=('127.0.0.1', 50000)) as direct:
        with TestClient(app, base_url=ORIGIN) as alice, TestClient(app, base_url=ORIGIN) as bob:
            owners = []
            for person, email in [(alice, 'alice@example.com'), (bob, 'bob@example.com')]:
                result = person.post('/api/auth/register', headers=headers(person),
                                     json={'email': email, 'password': 'Private test password 2026!'})
                assert result.status_code == 201
                owners.append(result.json()['user']['id'])
            yield {'alice': alice, 'bob': bob, 'owners': owners, 'db': db, 'old_ids': old_ids,
                   'app': app, 'private': private, 'direct': direct, 'cfg': cfg, 'settings': settings}


def test_two_users_own_creation_and_listing(environment):
    e = environment
    a = create(e['alice'], 'Alice only')
    b = create(e['bob'], 'Bob only')
    assert a.status_code == b.status_code == 201, (a.text, b.text)
    aid, bid = a.json()['session_id'], b.json()['session_id']
    assert aid != bid
    for person, own, other, owner in [(e['alice'], aid, bid, e['owners'][0]), (e['bob'], bid, aid, e['owners'][1])]:
        response = person.get(BASE)
        assert response.status_code == 200
        assert [item['session_id'] for item in response.json()['conversations']] == [own]
        assert person.get(BASE + '/' + own).status_code == 200
        assert person.get(BASE + '/' + other).status_code == 404
        assert e['db'].get_session(own).user_id == owner
    assert e['alice'].get('/api/agents').json() == {'agents': [{'id': AGENT_ID, 'name': 'Finanzas AI'}]}


@pytest.mark.parametrize('operation', ['read', 'rename', 'delete'])
def test_idor_other_user_denied_before_upstream(environment, operation):
    e = environment
    response = create(e['alice'], 'Alice secret')
    assert response.status_code == 201, response.text
    session_id = response.json()['session_id']
    class NeverCalled:
        def __getattr__(self, name):
            raise AssertionError('IDOR must be stopped before upstream I/O')
    original = e['app'].state.agentos
    e['app'].state.agentos = NeverCalled()
    try:
        path = BASE + '/' + session_id
        if operation == 'read':
            result = e['bob'].get(path)
        elif operation == 'rename':
            result = e['bob'].patch(path, headers=headers(e['bob']), json={'name': 'Attack'})
        else:
            result = e['bob'].request('DELETE', path, headers=headers(e['bob']), json={})
        assert result.status_code == 404
        assert result.json() == {'detail': 'Conversation not found'}
    finally:
        e['app'].state.agentos = original
    assert e['db'].get_session(session_id).session_data['session_name'] == 'Alice secret'


def test_rename_and_non_destructive_delete(environment):
    e = environment
    person = e['alice']
    response = create(person)
    assert response.status_code == 201, response.text
    session_id = response.json()['session_id']
    path = BASE + '/' + session_id
    response = person.patch(path, headers=headers(person), json={'name': 'Renamed'})
    assert response.status_code == 200, response.text
    assert response.json()['name'] == 'Renamed'
    assert person.request('DELETE', path, headers=headers(person), json={}).status_code == 204
    assert person.get(path).status_code == 404
    assert person.get(BASE).json()['conversations'] == []
    assert e['db'].get_session(session_id).session_data['session_name'] == 'Renamed'
    with sqlite3.connect(e['settings'].db_path) as appdb:
        assert appdb.execute('SELECT state FROM conversation_links WHERE session_id=?', (session_id,)).fetchone()[0] == 'deleted'


@pytest.mark.parametrize('payload', [
    {'name': 'Attack', 'user_id': 'forged'}, {'name': 'Attack', 'session_id': str(uuid4())},
    {'name': 'Attack', 'agent_id': 'other'}, {'name': 'Attack', 'metadata': {}},
    {'name': '   '}, {'name': 'line\nbreak'}, {'name': 'x' * 121},
])
def test_client_cannot_supply_identity(environment, payload):
    e = environment
    response = e['alice'].post(BASE, headers=headers(e['alice']), json=payload)
    assert response.status_code == 422


@pytest.mark.parametrize('identifier', ['not-a-uuid', '00000000-0000-4000-8000-000000000000', '..%2F..%2Fsessions', "x'OR'1'='1"])
def test_manipulated_ids(environment, identifier):
    e = environment
    assert e['alice'].get(BASE + '/' + identifier).status_code == 404


def test_agent_and_query_spoofing(environment):
    e = environment
    response = create(e['alice'])
    assert response.status_code == 201, response.text
    session_id = response.json()['session_id']
    assert e['alice'].get('/api/agents/other/conversations/' + session_id).status_code == 404
    assert e['alice'].get(BASE + '?user_id=' + e['owners'][1]).status_code == 422
    assert e['alice'].get(BASE + '/' + session_id + '?agent_id=other').status_code == 422
    assert e['alice'].get(BASE + '?limit=51').status_code == 422


def test_all_legacy_histories_inaccessible_and_unchanged(environment):
    e = environment
    before = [e['db'].get_session(sid).to_dict() for sid in e['old_ids']]
    for person in (e['alice'], e['bob']):
        assert person.get(BASE).json()['conversations'] == []
        for session_id in e['old_ids']:
            path = BASE + '/' + session_id
            assert person.get(path).status_code == 404
            assert person.patch(path, headers=headers(person), json={'name': 'Take over'}).status_code == 404
            assert person.request('DELETE', path, headers=headers(person), json={}).status_code == 404
    after = [e['db'].get_session(sid).to_dict() for sid in e['old_ids']]
    assert before == after
    assert all(row['user_id'] is None for row in after)


def test_private_contract_and_agno_jwt_isolation(environment):
    e = environment
    direct = e['direct']
    token = token_for(e['cfg'].signing_key, e['owners'][0])
    auth = {'Authorization': 'Bearer ' + token}
    assert direct.get('/internal/contract').status_code == 401
    assert direct.get('/internal/contract', headers={'Authorization': 'Bearer invalid'}).status_code == 401
    assert direct.get('/internal/contract', headers=auth).status_code == 200
    assert direct.get('/internal/contract', headers={**auth, 'Origin': ORIGIN}).status_code == 403
    assert direct.get('/docs', headers=auth).status_code == 404
    assert direct.delete('/sessions/' + e['old_ids'][0], headers=auth).status_code == 404
    # The actual Agno API overrides a forged owner with JWT sub on creation and reads.
    session_id = str(uuid4())
    result = direct.post('/sessions?type=agent', headers=auth,
                         json={'session_id': session_id, 'agent_id': AGENT_ID,
                               'user_id': e['owners'][1], 'session_name': 'Internal test'})
    assert result.status_code in (200, 201), result.text
    assert result.json()['user_id'] == e['owners'][0]
    bob_auth = {'Authorization': 'Bearer ' + token_for(e['cfg'].signing_key, e['owners'][1])}
    assert direct.get('/sessions/' + session_id + '?type=agent&user_id=' + e['owners'][0], headers=bob_auth).status_code == 404
    assert direct.post('/sessions/' + session_id + '/rename?type=agent&user_id=' + e['owners'][0],
                       headers=bob_auth, json={'session_name': 'Attack'}).status_code == 404
    assert direct.get('/sessions/' + e['old_ids'][0] + '?type=agent', headers=auth).status_code == 404
    assert direct.get('/sessions?type=agent', headers=bob_auth).json()['data'] == []
    # A session created outside our ledger stays inaccessible even to its matching owner.
    assert e['alice'].get(BASE + '/' + session_id).status_code == 404


def test_csrf_and_auth_required_on_conversations(environment):
    e = environment
    assert e['alice'].post(BASE, json={'name': 'No CSRF'}).status_code == 403
    anonymous = TestClient(e['app'], base_url=ORIGIN)
    assert anonymous.get(BASE).status_code == 401
    assert anonymous.post(BASE, headers=headers(anonymous), json={'name': 'Anonymous'}).status_code == 401


def test_raw_agentos_routes_and_streaming_not_exposed(environment):
    e = environment
    for route in ['/agents', '/sessions', '/sessions/' + e['old_ids'][0], '/agents/finanzas-ai/runs', '/api/agents/finanzas-ai/runs']:
        assert e['alice'].get(route).status_code == 404


@pytest.mark.parametrize('failure', ['500', '401', 'redirect', 'json', 'timeout'])
def test_upstream_failure_does_not_leak(environment, failure, caplog):
    e = environment
    result = create(e['alice'])
    assert result.status_code == 201, result.text
    session_id = result.json()['session_id']
    secret = 'INTERNAL-SECRET-and-other-user-private-data'
    def handler(request):
        if request.url.path == '/internal/contract':
            return httpx.Response(200, json=dict(PRIVATE_CONTRACT))
        if failure == 'timeout':
            raise httpx.ReadTimeout(secret, request=request)
        if failure == 'json':
            return httpx.Response(200, content=secret.encode())
        code = {'500': 500, '401': 401, 'redirect': 302}[failure]
        return httpx.Response(code, json={'detail': secret}, headers={'Location': 'https://evil.example/' + secret})
    replacement = AgentOSClient(e['cfg'], transport=httpx.MockTransport(handler))
    e['app'].state.agentos = replacement
    with caplog.at_level(logging.DEBUG):
        response = e['alice'].get(BASE + '/' + session_id)
    assert response.status_code == 503
    assert response.json() == {'detail': 'Conversation service unavailable'}
    assert secret not in response.text + caplog.text
    assert e['cfg'].signing_key not in response.text + caplog.text


@pytest.mark.parametrize('field,value', [
    ('user_id', 'different-owner'), ('user_id', None), ('agent_id', 'different-agent'),
    ('session_id', str(uuid4())), ('agent_session_id', str(uuid4())),
])
def test_upstream_identity_mismatch_is_rejected(environment, field, value):
    e = environment
    response = create(e['alice'])
    assert response.status_code == 201, response.text
    session_id = response.json()['session_id']
    calls = []
    def handler(request):
        calls.append((request.method, request.url.path))
        if request.url.path == '/internal/contract':
            return httpx.Response(200, json=dict(PRIVATE_CONTRACT))
        data = {'user_id': e['owners'][0], 'session_id': session_id, 'agent_session_id': session_id,
                'agent_id': AGENT_ID, 'session_name': 'Name', 'chat_history': []}
        data[field] = value
        return httpx.Response(200, json=data)
    e['app'].state.agentos = AgentOSClient(e['cfg'], transport=httpx.MockTransport(handler))
    result = e['alice'].patch(BASE + '/' + session_id, headers=headers(e['alice']), json={'name': 'Attack'})
    assert result.status_code == 503
    assert not any(method == 'POST' for method, _ in calls)


def test_unprotected_or_wrong_contract_fails_before_create(environment):
    e = environment
    calls = []
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(404, json={'detail': 'Old open AgentOS'})
    e['app'].state.agentos = AgentOSClient(e['cfg'], transport=httpx.MockTransport(handler))
    result = create(e['alice'])
    assert result.status_code == 503
    assert calls == ['/internal/contract']
    assert e['alice'].get(BASE).json()['conversations'] == []
    with sqlite3.connect(e['settings'].db_path) as db:
        assert db.execute('SELECT state FROM conversation_links').fetchall() == [('failed',)]


def test_safe_projection_excludes_internal_fields(environment):
    e = environment
    response = create(e['alice'])
    assert response.status_code == 201, response.text
    session_id = response.json()['session_id']
    def handler(request):
        if request.url.path == '/internal/contract':
            return httpx.Response(200, json=dict(PRIVATE_CONTRACT))
        return httpx.Response(200, json={'session_id': session_id, 'agent_session_id': session_id,
            'user_id': e['owners'][0], 'agent_id': AGENT_ID, 'session_name': 'Safe',
            'metadata': {'api_key': 'SECRET'}, 'agent_data': {'prompt': 'SECRET'},
            'chat_history': [{'role': 'system', 'content': 'SECRET'}, {'role': 'tool', 'content': 'SECRET'},
                             {'role': 'user', 'content': 'Hello'}, {'role': 'assistant', 'content': 'Hi', 'tools': 'SECRET'}]})
    e['app'].state.agentos = AgentOSClient(e['cfg'], transport=httpx.MockTransport(handler))
    response = e['alice'].get(BASE + '/' + session_id)
    assert response.status_code == 200
    assert response.json()['messages'] == [{'role': 'user', 'content': 'Hello'}, {'role': 'assistant', 'content': 'Hi'}]
    assert 'SECRET' not in response.text
    assert 'user_id' not in response.text


@pytest.mark.parametrize('claim,value', [('aud', 'wrong'), ('iss', 'wrong'), ('exp', 1)])
def test_private_jwt_constraints(environment, claim, value):
    e = environment
    token = token_for(e['cfg'].signing_key, e['owners'][0])
    claims = jwt.decode(token, options={'verify_signature': False})
    claims[claim] = value
    invalid = jwt.encode(claims, e['cfg'].signing_key, algorithm='HS256')
    assert e['direct'].get('/internal/contract', headers={'Authorization': 'Bearer ' + invalid}).status_code == 401


def test_internal_settings_prevent_ssrf_and_weak_credentials():
    for base in ['https://example.com', 'http://localhost:7778', 'http://127.0.0.1:7778/',
                 'http://user@127.0.0.1:7778', 'http://127.0.0.1:7778?x=1']:
        with pytest.raises(ValueError):
            InternalSettings(base_url=base, signing_key='x' * 40)
    with pytest.raises(ValueError):
        InternalSettings(signing_key='short')
    assert 'x' * 40 not in repr(InternalSettings(signing_key='x' * 40))


def test_schema_migration_preserves_auth_rows(tmp_path):
    # A minimal v1 fixture keeps the old user/session intact through the additive migration.
    settings = Settings(db_path=tmp_path / 'app.db')
    with sqlite3.connect(settings.db_path) as db:
        db.executescript('CREATE TABLE users (id TEXT PRIMARY KEY); CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id TEXT); PRAGMA user_version=1;')
        db.execute("INSERT INTO users VALUES ('existing-user')")
        db.execute("INSERT INTO sessions VALUES ('existing-session', 'existing-user')")
    upgrade_phase3(settings)
    upgrade_phase3(settings)
    with sqlite3.connect(settings.db_path) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 2
        assert db.execute('SELECT * FROM users').fetchall() == [('existing-user',)]
        assert db.execute('SELECT * FROM sessions').fetchall() == [('existing-session', 'existing-user')]
        assert db.execute('SELECT * FROM conversation_links').fetchall() == []


@pytest.mark.skipif(__import__('os').getenv('RUN_LOCAL_HTTP_TESTS') != '1', reason='Explicit loopback HTTP test; temporary data only')
def test_real_loopback_http_against_isolated_agentos(environment):
    """Real TCP, real JWT and real Sessions API; never targets the existing service/data."""
    import asyncio
    import socket
    import threading
    import time
    import uvicorn
    from apps.backend.agentos_client import AgentOSMissing
    e = environment
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(e['private'], log_level='error', access_log=False, lifespan='off'))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    before = [e['db'].get_session(sid).to_dict() for sid in e['old_ids']]
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        async def scenario():
            cfg = InternalSettings(base_url=f'http://127.0.0.1:{port}', signing_key=e['cfg'].signing_key)
            adapter = AgentOSClient(cfg)
            try:
                alice, bob = e['owners']
                aid, bid = str(uuid4()), str(uuid4())
                assert (await adapter.create(aid, alice, 'Alice TCP'))['session_id'] == aid
                assert (await adapter.create(bid, bob, 'Bob TCP'))['session_id'] == bid
                assert (await adapter.get(aid, alice))['name'] == 'Alice TCP'
                assert (await adapter.get(bid, bob))['name'] == 'Bob TCP'
                for sid, other in [(aid, bob), (bid, alice), (e['old_ids'][0], alice)]:
                    with pytest.raises(AgentOSMissing):
                        await adapter.get(sid, other)
                with sqlite3.connect(e['settings'].db_path) as ledger:
                    ledger.execute('INSERT INTO conversation_links VALUES(?,?,?,?,0,0)',(aid,alice,AGENT_ID,'active'))
                assert (await adapter.rename(aid, alice, 'Alice TCP renamed'))['name'] == 'Alice TCP renamed'
            finally:
                await adapter.close()
        asyncio.run(scenario())
        assert before == [e['db'].get_session(sid).to_dict() for sid in e['old_ids']]
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        sock.close()
        assert not thread.is_alive()


def test_private_runtime_rejects_ambient_keys(monkeypatch):
    from apps.backend.private_agentos import check_runtime
    monkeypatch.setenv('JWT_VERIFICATION_KEY', 'unexpected-ambient-key')
    with pytest.raises(RuntimeError, match='isolated'):
        check_runtime()


def test_missing_private_key_fails_before_loading_legacy(monkeypatch):
    import sys
    from apps.backend.private_agentos import create_private_app
    monkeypatch.delenv('AGENTOS_SIGNING_KEY', raising=False)
    monkeypatch.setenv('FINANZAS_SAFE_LAUNCH','1')
    before = 'agentos' in sys.modules
    with pytest.raises(ValueError):
        create_private_app()
    assert ('agentos' in sys.modules) == before


def test_internal_jwt_is_short_lived_and_has_no_admin_or_run_scope():
    cfg = InternalSettings(signing_key='test-only-' + 'z' * 40)
    owner = 'a' * 32
    token = token_for(cfg.signing_key, owner)
    claims = jwt.decode(token, cfg.signing_key, algorithms=['HS256'], audience=AUDIENCE, issuer='finanzas-backend')
    assert claims['sub'] == owner
    assert claims['exp'] - claims['iat'] == 60
    assert set(claims['scopes']) == {'agents:finanzas-ai:read', 'sessions:read', 'sessions:write'}
    assert 'session_id' not in claims


def test_private_perimeter_rejects_non_loopback_even_with_valid_jwt(environment):
    e = environment
    remote = TestClient(e['private'], base_url=e['cfg'].base_url, client=('203.0.113.10', 1234))
    token = token_for(e['cfg'].signing_key, e['owners'][0])
    assert remote.get('/internal/contract', headers={'Authorization': 'Bearer ' + token}).status_code == 403


def test_private_websockets_are_disabled(environment):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect) as error:
        with environment['direct'].websocket_connect('/agents/finanzas-ai/runs'):
            pytest.fail('WebSockets must remain closed in Phase 3')
    assert error.value.code == 1008
