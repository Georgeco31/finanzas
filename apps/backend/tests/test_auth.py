from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3

import pytest
from fastapi.testclient import TestClient

from apps.backend.auth import COOKIE, HASHER, Settings, create_app, digest

ORIGIN = 'https://localhost:8443'
PASSWORD = 'Una contraseña larga 2026!'

@pytest.fixture
def env(tmp_path):
    now = [1800000000]
    settings = Settings(db_path=tmp_path / 'app.db', origin=ORIGIN)
    app = create_app(settings, clock=lambda: now[0])
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, settings, now


def headers(client):
    result = client.get('/api/auth/csrf')
    assert result.status_code == 200
    return {'Origin': ORIGIN, 'X-CSRF-Token': result.json()['csrf_token']}


def register(client, email='person@example.com'):
    return client.post('/api/auth/register', headers=headers(client), json={'email': email, 'password': PASSWORD})


def query(settings, sql, args=()):
    with sqlite3.connect(settings.db_path) as db:
        return db.execute(sql, args).fetchall()


def test_full_lifecycle_and_hashes(env):
    client, settings, _ = env
    assert client.get('/api/auth/me').status_code == 401
    pre = headers(client)
    anonymous = client.cookies.get(COOKIE)
    result = client.post('/api/auth/register', headers=pre, json={'email': ' Person@Example.COM ', 'password': PASSWORD})
    assert result.status_code == 201
    assert result.json()['user']['email'] == 'person@example.com'
    cookie = result.headers['set-cookie']
    for flag in ['Secure', 'HttpOnly', 'SameSite=strict', 'Path=/', 'Max-Age=43200']:
        assert flag in cookie
    assert 'Domain=' not in cookie
    authenticated = client.cookies.get(COOKIE)
    assert authenticated != anonymous
    assert not query(settings, 'SELECT * FROM sessions WHERE token_hash=?', (digest(anonymous),))
    stored = query(settings, 'SELECT password_hash FROM users')[0][0]
    assert stored.startswith('$argon2id$v=19$m=65536,t=3,p=4$')
    assert HASHER.verify(stored, PASSWORD)
    assert query(settings, 'SELECT token_hash FROM sessions') == [(digest(authenticated),)]
    assert client.get('/api/auth/me').json()['user'] == result.json()['user']
    assert client.post('/api/auth/logout', headers=headers(client), json={}).status_code == 204
    assert client.get('/api/auth/me').status_code == 401
    client.cookies.set(COOKIE, authenticated, domain='localhost.local', path='/')
    assert client.get('/api/auth/me').status_code == 401
    client.cookies.clear()
    result = client.post('/api/auth/login', headers=headers(client), json={'email': 'PERSON@example.com', 'password': PASSWORD})
    assert result.status_code == 200
    assert client.cookies.get(COOKIE) != authenticated

@pytest.mark.parametrize('change', ['missing', 'wrong', 'origin', 'cross-site', 'stolen', 'old'])
def test_csrf(env, change):
    client, _, _ = env
    hdr = headers(client)
    if change == 'missing':
        hdr.pop('X-CSRF-Token')
    elif change == 'wrong':
        hdr['X-CSRF-Token'] = 'bad'
    elif change == 'origin':
        hdr['Origin'] = 'https://evil.example'
    elif change == 'cross-site':
        hdr['Sec-Fetch-Site'] = 'cross-site'
    elif change == 'stolen':
        with TestClient(client.app, base_url=ORIGIN) as other:
            hdr['X-CSRF-Token'] = headers(other)['X-CSRF-Token']
    elif change == 'old':
        assert register(client).status_code == 201
    assert client.post('/api/auth/register', headers=hdr, json={'email': 'other@example.com', 'password': PASSWORD}).status_code == 403

@pytest.mark.parametrize('body', [
    {'email': 'invalid', 'password': PASSWORD},
    {'email': 'a@example.com', 'password': 'short'},
    {'email': 'a@example.com', 'password': 'x' * 129},
    {'email': 'a@example.com', 'password': PASSWORD, 'admin': True},
    {'email': 123, 'password': PASSWORD},
    {'email': 'a@example.com', 'password': 123},
])
def test_validation_no_secret_echo(env, body):
    client, settings, _ = env
    result = client.post('/api/auth/register', headers=headers(client), json=body)
    assert result.status_code == 422
    assert result.json() == {'detail': 'Invalid credentials format'}
    assert not query(settings, 'SELECT * FROM users')


def test_credentials_and_duplicate(env):
    client, settings, _ = env
    assert register(client).status_code == 201
    assert register(client, 'PERSON@example.com').status_code == 409
    assert len(query(settings, 'SELECT * FROM users')) == 1
    failures = []
    for email in ['person@example.com', 'unknown@example.com']:
        result = client.post('/api/auth/login', headers=headers(client), json={'email': email, 'password': 'wrong'})
        assert result.status_code == 401
        failures.append(result.json())
    assert failures[0] == failures[1]

@pytest.mark.parametrize('mode', ['absolute', 'idle', 'anonymous'])
def test_expiration(env, mode):
    client, settings, now = env
    if mode == 'anonymous':
        hdr = headers(client)
        now[0] += settings.anonymous_seconds
        assert client.post('/api/auth/login', headers=hdr, json={'email': 'a@example.com', 'password': PASSWORD}).status_code == 401
    else:
        register(client)
        if mode == 'absolute':
            # Keep idle timeout fresh to isolate the absolute timeout.
            with sqlite3.connect(settings.db_path) as db:
                db.execute('UPDATE sessions SET last_seen=?', (now[0] + settings.session_seconds,))
            now[0] += settings.session_seconds
        else:
            now[0] += settings.idle_seconds
        assert client.get('/api/auth/me').status_code == 401
    assert not query(settings, 'SELECT * FROM sessions')


def test_idle_refresh_and_absolute_fixed(env):
    client, settings, now = env
    register(client)
    expiry = query(settings, 'SELECT expires_at FROM sessions')[0][0]
    now[0] += 1000
    assert client.get('/api/auth/me').status_code == 200
    now[0] += 1000
    assert client.get('/api/auth/me').status_code == 200
    assert query(settings, 'SELECT expires_at FROM sessions')[0][0] == expiry


def test_login_rate_limit_persists_restart(env):
    client, settings, now = env
    hdr = headers(client)
    for _ in range(10):
        assert client.post('/api/auth/login', headers=hdr, json={'email': 'a@example.com', 'password': PASSWORD}).status_code == 401
    with TestClient(create_app(settings, clock=lambda: now[0]), base_url=ORIGIN) as other:
        result = other.post('/api/auth/login', headers=headers(other), json={'email': 'a@example.com', 'password': PASSWORD})
        assert result.status_code == 429
        assert int(result.headers['retry-after']) == 900
    now[0] += 901
    assert client.post('/api/auth/login', headers=headers(client), json={'email': 'a@example.com', 'password': PASSWORD}).status_code == 401


def test_ip_limit_atomic_across_clients(tmp_path):
    settings = Settings(db_path=tmp_path / 'app.db', rate_limit=8)
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(lambda _: client.get('/api/auth/csrf').status_code, range(16)))
        assert codes.count(200) == 8
        assert codes.count(429) == 8


def test_transport_headers_body_and_private_routes(env):
    client, settings, _ = env
    with TestClient(client.app, base_url='http://localhost:8443') as insecure:
        assert insecure.get('/api/auth/me').status_code == 400
    hdr = headers(client)
    assert client.post('/api/auth/login', headers=hdr, content='x').status_code == 415
    hdr['Content-Type'] = 'application/json'
    assert client.post('/api/auth/login', headers=hdr, content=b'x' * 4097).status_code == 413
    assert client.post('/api/auth/login', headers=hdr, content=iter([b'x' * 2048] * 3)).status_code == 413
    for path in ['/agents', '/sessions', '/runs', '/docs', '/openapi.json']:
        assert client.get(path).status_code == 404
    assert client.get('/api/agents').status_code == 401
    result = client.get('/api/auth/me')
    assert result.headers['cache-control'] == 'no-store'
    assert result.headers['x-content-type-options'] == 'nosniff'
    assert 'access-control-allow-origin' not in result.headers
    assert settings.db_path.stat().st_mode & 0o777 == 0o600


def test_session_tampering_and_login_rotation(env):
    client, settings, _ = env
    register(client)
    old = client.cookies.get(COOKIE)
    result = client.post('/api/auth/login', headers=headers(client), json={'email': 'person@example.com', 'password': PASSWORD})
    assert result.status_code == 200
    assert not query(settings, 'SELECT * FROM sessions WHERE token_hash=?', (digest(old),))
    client.cookies.clear()
    client.cookies.set(COOKIE, 'x' * 43)
    assert client.get('/api/auth/me').status_code == 401


def test_configuration_rejects_unsafe_origin_or_db(tmp_path):
    for origin in ['http://localhost:8443', 'https://example.com/', 'https://user@example.com', 'https://example.com?x=1']:
        with pytest.raises(ValueError):
            Settings(origin=origin)
    with pytest.raises(ValueError):
        Settings(db_path=tmp_path / 'sesiones.db')
    legacy = tmp_path / 'legacy'
    legacy.write_text('unchanged')
    (tmp_path / 'app.db').symlink_to(legacy)
    with pytest.raises(ValueError):
        Settings(db_path=tmp_path / 'app.db')
    assert legacy.read_text() == 'unchanged'


def test_bootstrap_rejects_cross_site(env):
    client, _, _ = env
    result = client.get('/api/auth/csrf', headers={'Sec-Fetch-Site': 'cross-site'})
    assert result.status_code == 403
    assert 'set-cookie' not in result.headers
    assert client.get('/api/auth/csrf', headers={'host': 'evil.example'}).status_code == 400


def test_missing_origin_and_cookie(env):
    client, _, _ = env
    hdr = headers(client)
    hdr.pop('Origin')
    assert client.post('/api/auth/logout', headers=hdr, json={}).status_code == 403
    client.cookies.clear()
    hdr['Origin'] = ORIGIN
    assert client.post('/api/auth/logout', headers=hdr, json={}).status_code == 401


def test_register_limit(env):
    client, _, _ = env
    hdr = headers(client)
    for _ in range(5):
        assert client.post('/api/auth/register', headers=hdr, json={'email': 'a@example.com', 'password': PASSWORD}).status_code == (201 if _ == 0 else 409)
        # Refresh token after successful registration; duplicate requests also count.
        hdr = headers(client)
    assert client.post('/api/auth/register', headers=hdr, json={'email': 'b@example.com', 'password': PASSWORD}).status_code == 429


def test_duplicate_registration_is_atomic(env):
    client, settings, _ = env
    hdr = headers(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post('/api/auth/register', headers=hdr, json={'email': 'same@example.com', 'password': PASSWORD}).status_code, range(2)))
    assert sorted(results) == [201, 409]
    assert len(query(settings, 'SELECT * FROM users')) == 1


def test_sql_input_is_data(env):
    client, settings, _ = env
    assert register(client, "x'or'1'='1@example.com").status_code == 201
    assert len(query(settings, 'SELECT * FROM users')) == 1


def test_backend_never_opens_legacy_persistence(env, monkeypatch):
    client, settings, _ = env
    original = sqlite3.connect
    opened = []
    def restricted(database, *args, **kwargs):
        opened.append(Path(database).resolve())
        assert Path(database).resolve() == settings.db_path.resolve()
        return original(database, *args, **kwargs)
    monkeypatch.setattr(sqlite3, 'connect', restricted)
    assert register(client).status_code == 201
    assert client.get('/api/auth/me').status_code == 200
    assert client.post('/api/auth/logout', headers=headers(client), json={}).status_code == 204
    assert opened
