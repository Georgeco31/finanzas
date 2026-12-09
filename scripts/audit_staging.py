"""Audit Git's index without printing secrets. Does not stage, commit, push or modify files."""
from pathlib import Path
import re
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(['git',*args],cwd=ROOT)


def audit():
    names=[n for n in git('diff','--cached','--name-only','--diff-filter=ACMR','-z').decode().split('\0') if n]
    secrets=[]
    env=ROOT/'.env'
    if env.exists():
        # dotenv stays a local dependency; never show variable values in this report.
        from dotenv import dotenv_values
        secrets.extend(v.encode() for k,v in dotenv_values(env).items() if v and len(v)>=16 and re.search('KEY|SECRET|TOKEN|PASSWORD',k,re.I))
    key=ROOT/'.runtime/agentos-signing.key'
    if key.exists():secrets.append(key.read_bytes().strip())
    # Include local user identifiers without revealing them or opening a writable DB.
    database=ROOT/'app.db'
    if database.exists():
        import sqlite3
        with sqlite3.connect(database.as_uri()+'?mode=ro&immutable=1',uri=True) as db:
            for row in db.execute('SELECT id,email,password_hash FROM users'):
                secrets.extend(value.encode() for value in row if value and len(value)>=12)
    forbidden_parts={'.runtime','.local-tls','.venv','venv','node_modules','.next','backups','artifacts','test-results','playwright-report','__pycache__','.pytest_cache','.impeccable','.taste-skill','.finanzas-locks'}
    forbidden_suffix=re.compile(r'\.(?:db|sqlite3?)(?:-|$)|\.(?:pem|key|p12|pfx|crt|cer|csr|srl|log|pyc)$',re.I)
    patterns=[re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----'),re.compile(rb'AIza[0-9A-Za-z_-]{30,}'),re.compile(rb'gh[pousr]_[A-Za-z0-9]{30,}'),re.compile(rb'AKIA[0-9A-Z]{16}'),re.compile(rb'sk-(?:proj-|live-)?[A-Za-z0-9_-]{32,}')]
    findings=[]
    for name in names:
        path=Path(name)
        if forbidden_parts.intersection(path.parts) or any(p.startswith('base_vectorial') for p in path.parts) or forbidden_suffix.search(path.name) or (path.name.startswith('.env') and path.name!='.env.example'):
            findings.append((name,'private/generated path'))
        content=git('show',':'+name)
        if any(value and value in content for value in secrets):findings.append((name,'matches a real local credential'))
        if any(pattern.search(content) for pattern in patterns):findings.append((name,'credential/private-key pattern'))
        mode=git('ls-files','-s','--',name).decode().split(' ',1)[0]
        if mode=='120000':findings.append((name,'symlink requires manual review'))
    if findings:
        for name,reason in findings:print(f'FAIL {name}: {reason}')
        return 1
    print(f'PASS: {len(names)} staged files; no private paths, known local secrets or supported credential patterns detected.')
    print('Scope: index only; pattern checks do not guarantee detection of every possible secret.')
    return 0
if __name__=='__main__':sys.exit(audit())
