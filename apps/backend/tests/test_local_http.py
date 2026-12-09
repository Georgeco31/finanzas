"""Regressions: public HTTP cannot weaken cookies or launcher transport."""
import pytest
from fastapi.testclient import TestClient
from apps.backend.auth import Settings, create_app
from scripts.start_finanzas import environment, UnsafeStartup

@pytest.mark.parametrize('host', ['localhost', '127.0.0.1', '0.0.0.0', 'example.com'])
def test_http_origin_rejected(host):
    with pytest.raises(ValueError, match='HTTPS'):
        Settings(origin=f'http://{host}:8443')

def test_http_requests_rejected(tmp_path):
    with TestClient(create_app(Settings(db_path=tmp_path/'app.db')), base_url='http://localhost:8443') as client:
        response=client.get('/api/auth/csrf')
        assert response.status_code == 400
        assert 'set-cookie' not in response.headers
        assert response.headers['strict-transport-security']

def test_launcher_refuses_old_http_switch(tmp_path, monkeypatch):
    monkeypatch.setenv('FINANZAS_LOCAL_HTTP','1')
    with pytest.raises(UnsafeStartup, match='HTTP mode was removed'):
        environment(tmp_path)
