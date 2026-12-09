"""Fresh installs are independent of private databases and never replace existing keys/data."""
import hashlib
from pathlib import Path
import sqlite3
import pytest
from scripts.setup_local import setup
from scripts import backup_phase2


def test_fresh_setup_and_backup_without_legacy_sessions(tmp_path,monkeypatch):
    setup(tmp_path)
    with sqlite3.connect(tmp_path/'app.db') as db:
        assert db.execute('PRAGMA user_version').fetchone()[0]==5
        assert db.execute('SELECT count(*) FROM users').fetchone()[0]==0
    key=tmp_path/'.runtime/agentos-signing.key'
    assert key.stat().st_mode & 0o777 == 0o600
    (tmp_path/'agentos.py').write_text('# disposable fixture')
    monkeypatch.setattr(backup_phase2,'ROOT',tmp_path)
    snapshot=backup_phase2.backup()
    assert (snapshot/'consistent/sesiones.db').exists()
    checksums={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in [tmp_path/'app.db',tmp_path/'sesiones.db',key]}
    with pytest.raises(RuntimeError,match='Existing persistence'):setup(tmp_path)
    assert all(hashlib.sha256(p.read_bytes()).hexdigest()==h for p,h in checksums.items())


def test_existing_signing_key_preserved_on_new_setup(tmp_path):
    runtime=tmp_path/'.runtime';runtime.mkdir(mode=0o700)
    key=runtime/'agentos-signing.key';key.write_text('disposable-fixture-key-'*3);key.chmod(0o600)
    before=key.read_bytes();setup(tmp_path);assert key.read_bytes()==before


def test_bad_existing_key_fails_before_creating_databases(tmp_path):
    runtime=tmp_path/'.runtime';runtime.mkdir(mode=0o700)
    key=runtime/'agentos-signing.key';key.write_text('invalid');key.chmod(0o600)
    with pytest.raises(ValueError):setup(tmp_path)
    assert not (tmp_path/'app.db').exists()
    assert key.read_text()=='invalid'
