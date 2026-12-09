"""Read-only legacy backup. Run from the project root before persistence changes."""
from pathlib import Path
import datetime
import hashlib
import json
import shutil
import sqlite3
import os
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def backup():
    target = ROOT / 'backups' / datetime.datetime.now(datetime.timezone.utc).strftime('phase2-%Y%m%dT%H%M%S%fZ')
    target.mkdir(parents=True, mode=0o700)
    files = [ROOT / 'agentos.py', *ROOT.glob('sesiones.db*')]
    for directory in ROOT.glob('base_vectorial*'):
        files.extend(p for p in directory.rglob('*') if p.is_file())
    if (ROOT / 'app.db').exists():
        files.extend(ROOT.glob('app.db*'))
    before = {str(p.relative_to(ROOT)): digest(p) for p in files}
    for p in files:
        dst = target / 'raw' / p.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dst)
        os.chmod(dst, 0o600)
    # SQLite's online backup includes committed WAL records without checkpointing source.
    for p in files:
        if p.name.endswith(('.db', '.sqlite3')):
            dst = target / 'consistent' / p.relative_to(ROOT)
            dst.parent.mkdir(parents=True, exist_ok=True)
            # Never open a protected original in SQLite: even a read-only last connection
            # can affect WAL/SHM lifecycle. Recover a private copy of the captured bytes.
            with tempfile.TemporaryDirectory(prefix='.sqlite-copy-', dir=target) as working:
                copied = Path(working) / p.name
                shutil.copyfile(target / 'raw' / p.relative_to(ROOT), copied)
                for suffix in ('-wal', '-shm', '-journal'):
                    sidecar = target / 'raw' / (str(p.relative_to(ROOT)) + suffix)
                    if sidecar.exists():
                        shutil.copyfile(sidecar, Path(str(copied) + suffix))
                with sqlite3.connect(copied.as_uri() + '?mode=ro', uri=True) as src:
                    with sqlite3.connect(dst) as out:
                        src.backup(out)
                        assert out.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            os.chmod(dst, 0o600)
    after = {str(p.relative_to(ROOT)): digest(p) for p in files}
    # Reject snapshots if external writers changed files during capture (including Chroma indexes).
    if before != after:
        raise RuntimeError(f'Source changed during backup; discard {target} and retry while idle')
    for name, checksum in before.items():
        assert digest(target / 'raw' / name) == checksum
    with sqlite3.connect((target / 'consistent/sesiones.db').as_uri() + '?mode=ro', uri=True) as db:
        has_sessions = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='agno_sessions'").fetchone()
        ownership = db.execute('SELECT session_id, user_id FROM agno_sessions ORDER BY session_id').fetchall() if has_sessions else []
    manifest = {'source_sha256': before, 'legacy_ownership': ownership,
                'notes': 'consistent/ contains restorable SQLite snapshots; raw/ preserves original WAL/SHM and Chroma indexes. No ownership migration.'}
    (target / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    os.chmod(target / 'manifest.json', 0o600)
    print(target)
    print(f'Conversations: {len(ownership)}; unassigned: {sum(not row[1] for row in ownership)}')
    return target

if __name__ == '__main__':
    backup()
