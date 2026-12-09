"""Opt-in HTTPS smoke test. Creates a test user in the local app.db."""
from pathlib import Path
import secrets
import ssl
import httpx

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'https://localhost:8443'
context = ssl.create_default_context(cafile=str(ROOT / '.local-tls/ca.pem'))
credentials = {'email': f'local-test-{secrets.token_hex(6)}@example.com',
               'password': secrets.token_urlsafe(24)}
with httpx.Client(base_url=ORIGIN, verify=context, trust_env=False) as client:
    def headers():
        result = client.get('/api/auth/csrf')
        result.raise_for_status()
        return {'Origin': ORIGIN, 'X-CSRF-Token': result.json()['csrf_token']}
    def post(path, body, status):
        result = client.post('/api/auth/' + path, headers=headers(), json=body)
        assert result.status_code == status, (path, result.status_code)
    post('register', credentials, 201)
    assert client.get('/api/auth/me').json()['user']['email'] == credentials['email']
    post('logout', {}, 204)
    assert client.get('/api/auth/me').status_code == 401
    post('login', credentials, 200)
    assert client.get('/api/auth/me').status_code == 200
    post('logout', {}, 204)
print('HTTPS register/me/logout/login/me/logout: OK; test user retained in app.db')
