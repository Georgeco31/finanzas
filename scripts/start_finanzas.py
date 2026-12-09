"""The only supported local startup. No frontend, migration, fallback or automatic process kill."""
from pathlib import Path
import argparse
import asyncio
import os
import socket
import sqlite3
import stat
import ssl
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from apps.backend.startup import UnsafeStartup, verify_private_startup


def port_free(port):
    for host,family in [('127.0.0.1',socket.AF_INET),('::1',socket.AF_INET6)]:
        with socket.socket(family,socket.SOCK_STREAM) as sock:
            sock.settimeout(0.2)
            if sock.connect_ex((host,port)) == 0:
                return False
    return True


def environment(root=ROOT):
    from dotenv import dotenv_values
    # Shell values take precedence; secrets never enter logs or command arguments.
    env={**{k:v for k,v in dotenv_values(root/".env").items() if v is not None}, **os.environ}
    if env.get('WEB_CONCURRENCY','1')!='1': raise UnsafeStartup('In-memory AgentOS resume requires one worker')
    if any(env.get(k) for k in ['JWT_VERIFICATION_KEY','JWT_JWKS_FILE','OS_SECURITY_KEY']):
        raise UnsafeStartup('Remove ambient AgentOS credentials before starting')
    if env.get('AGENTOS_INTERNAL_URL','http://127.0.0.1:7777') != 'http://127.0.0.1:7777':
        raise UnsafeStartup('An alternative AgentOS origin is forbidden')
    if env.get('FINANZAS_LOCAL_HTTP') == '1':
        raise UnsafeStartup('HTTP mode was removed; use HTTPS localhost')
    if env.get('FINANZAS_INDEX_KNOWLEDGE') == '1':
        raise UnsafeStartup('Indexing must be run separately with explicit embedding authorization')
    origin = 'https://localhost:8443'
    if env.get('APP_ORIGIN',origin) != origin:
        raise UnsafeStartup('The supported local BFF origin is https://localhost:8443')
    if any(not port_free(port) for port in (7777,7778,8443)):
        raise UnsafeStartup('A reserved port is occupied. Inspect its process; this launcher never stops existing services')
    key=root/'.runtime/agentos-signing.key'
    if key.is_symlink() or not key.is_file() or stat.S_IMODE(key.stat().st_mode) != 0o600:
        raise UnsafeStartup('A signing key file with permissions 0600 is required')
    if stat.S_IMODE(key.parent.stat().st_mode) != 0o700:
        raise UnsafeStartup('The runtime directory must have permissions 0700')
    from apps.backend.agentos_client import InternalSettings
    secret=key.read_text().strip()
    InternalSettings(signing_key=secret)
    if not all((root/'.local-tls'/name).is_file() for name in ['key.pem','cert.pem']):
        raise UnsafeStartup('Prepare the local HTTPS certificate before starting')
    if stat.S_IMODE((root/'.local-tls/key.pem').stat().st_mode) != 0o600:
        raise UnsafeStartup('TLS private key requires permissions 0600')
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(root/'.local-tls/cert.pem',root/'.local-tls/key.pem')
    except (OSError,ssl.SSLError):
        raise UnsafeStartup('The local TLS certificate/key pair is invalid') from None
    path=root/'app.db'
    if not path.exists():
        raise UnsafeStartup('Initialize or migrate app.db explicitly before starting')
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        if db.execute('PRAGMA user_version').fetchone()[0] != 5:
            raise UnsafeStartup('Run the backed-up Phase 4 migration first')
    if not env.get('GOOGLE_API_KEY'):
        raise UnsafeStartup('GOOGLE_API_KEY is required by the unchanged financial agent')
    env.update(FINANZAS_SAFE_LAUNCH='1',AGENTOS_SIGNING_KEY=secret,
               AGENTOS_INTERNAL_URL='http://127.0.0.1:7777',APP_ORIGIN=origin)
    return env


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true',help='Check preconditions without starting any process')
    args=parser.parse_args()
    children=[]
    try:
        env=environment()
        if args.check:
            print('Secure local startup preconditions: OK')
            return
        os.environ.update({k:env[k] for k in ['FINANZAS_SAFE_LAUNCH','AGENTOS_SIGNING_KEY','AGENTOS_INTERNAL_URL']})
        private=subprocess.Popen([sys.executable,'-m','uvicorn','apps.backend.private_agentos:create_private_app','--factory',
                                  '--host','127.0.0.1','--port','7777','--no-proxy-headers','--no-access-log','--workers','1'],cwd=ROOT,env=env)
        children.append(private)
        deadline=time.monotonic()+30
        while True:
            if private.poll() is not None:
                raise UnsafeStartup('Private AgentOS failed to start')
            try:
                asyncio.run(verify_private_startup())
                break
            except UnsafeStartup:
                if time.monotonic()>=deadline:
                    raise
                time.sleep(0.25)
        tls_args = ['--ssl-keyfile',str(ROOT/'.local-tls/key.pem'),'--ssl-certfile',str(ROOT/'.local-tls/cert.pem')]
        public=subprocess.Popen([sys.executable,'-m','uvicorn','apps.backend.main:app','--host','127.0.0.1','--port','8443',
                                 '--no-proxy-headers','--no-access-log','--workers','1']+tls_args,cwd=ROOT,env=env)
        children.append(public)
        while all(child.poll() is None for child in children):
            time.sleep(0.1)
        raise UnsafeStartup('A managed service exited; stopping the other service. No fallback')
    except UnsafeStartup as error:
        print(str(error),file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        # Only children created here are interrupted. Never touch a preexisting process.
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill(); child.wait()

if __name__=='__main__':
    sys.exit(main() or 0)
