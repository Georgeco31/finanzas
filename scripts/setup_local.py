"""Prepare NEW installations only; never overwrite existing databases or signing keys."""
from pathlib import Path
import os
import secrets
import sqlite3
import stat
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from apps.backend.auth import Settings, initialize
from apps.backend.agentos_client import InternalSettings


def setup(root=ROOT):
    root=Path(root).resolve()
    # Refuse all existing persistence; migrations require the existing backup tools.
    protected=[root/'app.db',root/'sesiones.db',root/'base_vectorial_finanzas_v1']
    if any(p.exists() or p.is_symlink() for p in protected):
        raise RuntimeError('Existing persistence detected; no changes made. Use backed-up migration procedures.')
    runtime=root/'.runtime'
    if runtime.is_symlink():raise RuntimeError('Runtime directory must not be a symlink')
    key=runtime/'agentos-signing.key'
    if key.exists() or key.is_symlink():
        if key.is_symlink() or not key.is_file() or stat.S_IMODE(key.stat().st_mode)!=0o600:
            raise RuntimeError('Existing signing key must be a regular file with permissions 0600')
        InternalSettings(signing_key=key.read_text().strip())
    runtime.mkdir(mode=0o700,exist_ok=True)
    if stat.S_IMODE(runtime.stat().st_mode)!=0o700:
        raise RuntimeError('Runtime directory requires permissions 0700')
    if not key.exists():
        fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream:stream.write(secrets.token_urlsafe(48)+'\n')
    initialize(Settings(db_path=root/'app.db'))
    # Create a blank history DB exclusively; Agno provisions its session tables on first use.
    fd=os.open(root/'sesiones.db',os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    with sqlite3.connect(root/'sesiones.db') as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    print('New app.db schema 5, empty history and local signing key prepared. No Gemini calls.')

if __name__=='__main__':
    try:setup()
    except RuntimeError as error:raise SystemExit(str(error))
