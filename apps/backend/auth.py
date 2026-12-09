"""Authentication and authenticated BFF. Never imports legacy agentos.py or its databases."""
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
import hashlib
import asyncio
import hmac
import os
import re
import secrets
import sqlite3
import time

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parents[2]
COOKIE = '__Host-finanzas_session'
HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, type=Type.ID)

@dataclass(frozen=True)
class Settings:
    db_path: Path = ROOT / 'app.db'
    origin: str = 'https://localhost:8443'
    session_seconds: int = 43200
    idle_seconds: int = 1800
    anonymous_seconds: int = 600
    rate_limit: int = 60
    reconcile_enabled: bool = False
    run_seconds: float = 120
    gap_seconds: float = 2
    reorder_events: int = 32
    reorder_bytes: int = 131072
    journal_retention_seconds: int = 604800
    journal_max_bytes: int = 67108864
    database_max_bytes: int = 268435456
    journal_cleanup_enabled: bool = True

    def __post_init__(self):
        import math
        if not all(math.isfinite(x) for x in (self.run_seconds,self.gap_seconds)) or self.reorder_events>256 or self.reorder_bytes>1048576:
            raise ValueError('Invalid streaming bounds')
        if min(self.run_seconds,self.gap_seconds,self.reorder_events,self.reorder_bytes,self.journal_retention_seconds,self.journal_max_bytes,self.database_max_bytes)<=0:
            raise ValueError('Streaming limits must be positive')
        url = urlsplit(self.origin)
        if (url.scheme != 'https' or not url.hostname
                or url.path or url.query or url.fragment or url.username or url.password):
            raise ValueError('APP_ORIGIN must be an exact HTTPS origin without path or credentials')
        if self.db_path.name != 'app.db' or self.db_path.resolve() != (self.db_path.parent.resolve() / 'app.db'):
            raise ValueError('Authentication database must be an independent app.db (no symlinks)')
        if min(self.session_seconds, self.idle_seconds, self.anonymous_seconds, self.rate_limit) <= 0:
            raise ValueError('Timeouts and limits must be positive')

@contextmanager
def connection(settings):
    db = sqlite3.connect(settings.db_path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        with db:
            yield db
    finally:
        db.close()

def initialize(settings):
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation avoids touching legacy persistence. Existing app.db must be backed up before upgrades.
    fd = os.open(settings.db_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600) if not settings.db_path.exists() else None
    if fd is not None:
        os.close(fd)
    with connection(settings) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 5:
            return
        if version == 4:
            raise RuntimeError("Back up and run scripts/migrate_phase4r.py before starting schema 5")
        if version == 3:
            raise RuntimeError("Back up and run scripts/migrate_phase4.py before starting schema 4")
        if version == 2:
            raise RuntimeError("Back up and run scripts/migrate_phase3r.py before starting schema 3")
        if version == 1:
            raise RuntimeError('Back up and run scripts/migrate_phase3.py before starting schema 2')
        if version != 0 or db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]:
            raise RuntimeError('Unknown database schema; back up before migrating')
        db.executescript('''
        CREATE TABLE users (
            id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL, created_at INTEGER NOT NULL
        );
        CREATE TABLE sessions (
            token_hash TEXT PRIMARY KEY, user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
            created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, last_seen INTEGER NOT NULL
        );
        CREATE INDEX sessions_expiry ON sessions(expires_at);
        CREATE TABLE rate_limits (
            key TEXT PRIMARY KEY, hits INTEGER NOT NULL, expires_at INTEGER NOT NULL
        );
        PRAGMA user_version=1;
        ''')
    upgrade_phase3(settings)
    upgrade_phase3r(settings)
    upgrade_phase4(settings)
    upgrade_phase4r(settings)

def upgrade_phase3(settings):
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 2:
            return
        if version != 1:
            raise RuntimeError('Unsupported authentication schema')
        db.execute("CREATE TABLE conversation_links (session_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id), agent_id TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending', 'active', 'deleted')), created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL)")
        db.execute('CREATE INDEX conversation_owner ON conversation_links(owner_id, agent_id, state, created_at)')
        db.execute('PRAGMA user_version=2')

def upgrade_phase3r(settings):
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 3:
            return
        if version != 2:
            raise RuntimeError('Schema 2 required before Phase 3R migration')
        # Preserve the old ledger as an archive; no conversation row or Agno table is deleted.
        db.execute('ALTER TABLE conversation_links RENAME TO conversation_links_v2_archive')
        db.execute('DROP INDEX conversation_owner')
        db.execute("CREATE TABLE conversation_links (session_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id), agent_id TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','uncertain','failed','active','deleted')), created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL)")
        db.execute('INSERT INTO conversation_links SELECT * FROM conversation_links_v2_archive')
        db.execute('CREATE INDEX conversation_owner ON conversation_links(owner_id,agent_id,state,created_at)')
        db.execute("CREATE TABLE creation_operations (owner_id TEXT NOT NULL REFERENCES users(id), agent_id TEXT NOT NULL, key_hash TEXT NOT NULL, session_id TEXT NOT NULL UNIQUE REFERENCES conversation_links(session_id), request_hash TEXT, name TEXT, state TEXT NOT NULL CHECK(state IN ('pending','uncertain','failed','active')), checks INTEGER NOT NULL DEFAULT 0, next_check INTEGER, manual_review INTEGER NOT NULL DEFAULT 0, sent INTEGER NOT NULL DEFAULT 1, last_error TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, PRIMARY KEY(owner_id,agent_id,key_hash))")
        db.execute('CREATE INDEX creation_due ON creation_operations(state,manual_review,next_check)')
        # Prior pending rows have unknown request identity. Preserve them for manual GET-only reconciliation.
        rows = db.execute("SELECT * FROM conversation_links WHERE state='pending'").fetchall()
        for row in rows:
            db.execute("INSERT INTO creation_operations(owner_id,agent_id,key_hash,session_id,state,checks,manual_review,sent,last_error,created_at,updated_at) VALUES(?,?,?,?, 'uncertain',0,1,1,'legacy_pending',?,?)",
                       (row['owner_id'],row['agent_id'],hashlib.sha256(('legacy:'+row['session_id']).encode()).hexdigest(),row['session_id'],row['created_at'],row['updated_at']))
        db.execute("UPDATE conversation_links SET state='uncertain' WHERE state='pending'")
        db.execute('PRAGMA user_version=3')

def upgrade_phase4(settings):
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        version=db.execute('PRAGMA user_version').fetchone()[0]
        if version==4: return
        if version!=3: raise RuntimeError('Schema 3 required')
        db.execute("CREATE TABLE message_runs(run_id TEXT PRIMARY KEY,owner_id TEXT NOT NULL REFERENCES users(id),agent_id TEXT NOT NULL,session_id TEXT NOT NULL REFERENCES conversation_links(session_id),key_hash TEXT NOT NULL,request_hash TEXT NOT NULL,message TEXT NOT NULL,state TEXT NOT NULL,sent INTEGER NOT NULL DEFAULT 0,remote_claimed INTEGER NOT NULL DEFAULT 0,cancel_requested INTEGER NOT NULL DEFAULT 0,native_index INTEGER NOT NULL DEFAULT -1,content TEXT NOT NULL DEFAULT '',verified INTEGER NOT NULL DEFAULT 0,recoveries INTEGER NOT NULL DEFAULT 0,error TEXT,created_at INTEGER NOT NULL,updated_at INTEGER NOT NULL,UNIQUE(owner_id,key_hash))")
        db.execute("CREATE UNIQUE INDEX one_session_run ON message_runs(session_id) WHERE state IN ('pending','active','uncertain','cancelling','unrecoverable','paused')")
        db.execute('CREATE TABLE run_events(run_id TEXT NOT NULL REFERENCES message_runs(run_id),seq INTEGER NOT NULL,native_index INTEGER,payload TEXT NOT NULL,PRIMARY KEY(run_id,seq),UNIQUE(run_id,native_index))')
        db.execute('PRAGMA user_version=4')

def upgrade_phase4r(settings):
    """Explicit, additive migration. Never run against an existing database at startup."""
    with connection(settings) as db:
        db.execute('BEGIN IMMEDIATE')
        version=db.execute('PRAGMA user_version').fetchone()[0]
        if version==5: return
        if version!=4: raise RuntimeError('Schema 4 required')
        for column in ('journal_expired INTEGER NOT NULL DEFAULT 0','last_seq INTEGER NOT NULL DEFAULT -1',
                       'native_terminal_index INTEGER','terminal_at INTEGER','terminal_ready INTEGER NOT NULL DEFAULT 0','events_complete INTEGER NOT NULL DEFAULT 1','gap_since REAL'):
            db.execute('ALTER TABLE message_runs ADD COLUMN '+column)
        db.execute("UPDATE message_runs SET last_seq=COALESCE((SELECT MAX(seq) FROM run_events e WHERE e.run_id=message_runs.run_id),-1),terminal_at=CASE WHEN state IN ('completed','failed','cancelled') THEN updated_at END")
        db.execute('CREATE TABLE run_reorder(run_id TEXT NOT NULL REFERENCES message_runs(run_id),native_index INTEGER NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,native_index))')
        db.execute('CREATE TABLE run_readers(token TEXT PRIMARY KEY,run_id TEXT NOT NULL REFERENCES message_runs(run_id),expires_at REAL NOT NULL)')
        db.execute('CREATE INDEX journal_retention ON message_runs(terminal_at,journal_expired)')
        db.execute('PRAGMA user_version=5')

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def csrf(token):
    return hmac.new(token.encode(), b'finanzas-csrf-v1', hashlib.sha256).hexdigest()

class Credentials(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator('email')
    @classmethod
    def normalize_email(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r'[a-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+', value, re.ASCII):
            raise ValueError('Invalid email')
        return value

class Registration(Credentials):
    password: str = Field(min_length=12, max_length=128)


def create_app(settings=None, *, clock=time.time, agentos_client=None):
    production = settings is None
    settings = settings or Settings(reconcile_enabled=True, origin=os.getenv('APP_ORIGIN', 'https://localhost:8443'),
        **{field:float(os.environ[env]) if field in ('run_seconds','gap_seconds') else int(os.environ[env])
           for field,env in {'run_seconds':'FINANZAS_RUN_SECONDS','gap_seconds':'FINANZAS_GAP_SECONDS',
                            'journal_retention_seconds':'FINANZAS_JOURNAL_RETENTION_SECONDS',
                            'journal_max_bytes':'FINANZAS_JOURNAL_MAX_BYTES','database_max_bytes':'FINANZAS_DATABASE_MAX_BYTES'}.items() if env in os.environ})
    cookie_name = COOKIE
    dummy_hash = HASHER.hash(secrets.token_urlsafe(32))

    @asynccontextmanager
    async def lifespan(app):
        if production:
            from .startup import require_safe_launcher, verify_private_startup
            require_safe_launcher()
            await verify_private_startup()
        initialize(settings)
        from .agentos_client import AgentOSClient, DisabledAgentOS, InternalSettings
        app.state.agentos = agentos_client or (AgentOSClient(InternalSettings.from_env())
                                               if os.getenv('AGENTOS_SIGNING_KEY') else DisabledAgentOS())
        app.state.creations = CreationService(settings, connection, app.state.agentos, clock=clock)
        worker = asyncio.create_task(app.state.creations.worker()) if settings.reconcile_enabled else None
        app.state.runs = RunService(settings, connection, lambda: app.state.agentos, clock=clock)
        await app.state.runs.recover_startup()
        run_worker=asyncio.create_task(app.state.runs.worker()) if settings.reconcile_enabled else None
        try:
            yield
        finally:
            if run_worker:
                run_worker.cancel()
                try: await run_worker
                except asyncio.CancelledError: pass
            await app.state.runs.close()
            if worker:
                worker.cancel()
                try:
                    await worker
                except asyncio.CancelledError:
                    pass
            await app.state.agentos.close()

    app = FastAPI(title='Finanzas AI authentication', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[urlsplit(settings.origin).hostname])

    def limit(key, maximum, window):
        now = int(clock())
        with connection(settings) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM rate_limits WHERE expires_at <= ?', (now,))
            row = db.execute('SELECT * FROM rate_limits WHERE key=?', (digest(key),)).fetchone()
            if row and row['hits'] >= maximum:
                raise HTTPException(429, 'Too many requests', headers={'Retry-After': str(row['expires_at'] - now)})
            db.execute('INSERT INTO rate_limits VALUES (?, 1, ?) ON CONFLICT(key) DO UPDATE SET hits=hits+1', (digest(key), now + window))

    def session(request, required=True):
        token = request.cookies.get(cookie_name, '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
            if required:
                raise HTTPException(401, 'Authentication required')
            return None
        now = int(clock())
        with connection(settings) as db:
            row = db.execute('SELECT * FROM sessions WHERE token_hash=?', (digest(token),)).fetchone()
            if row and (row['expires_at'] <= now or row['last_seen'] + settings.idle_seconds <= now):
                db.execute('DELETE FROM sessions WHERE token_hash=?', (digest(token),))
                row = None
        if row is None and required:
            raise HTTPException(401, 'Authentication required')
        return row

    def issue(response, request, user_id):
        token = secrets.token_urlsafe(32)
        now = int(clock())
        duration = settings.session_seconds if user_id else settings.anonymous_seconds
        with connection(settings) as db:
            db.execute('DELETE FROM sessions WHERE expires_at <= ? OR last_seen <= ?', (now, now - settings.idle_seconds))
            db.execute('DELETE FROM sessions WHERE token_hash=?', (digest(request.cookies.get(cookie_name, '')),))
            db.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?)', (digest(token), user_id, now, now + duration, now))
        response.set_cookie(cookie_name, token, max_age=duration, secure=True, httponly=True, samesite='strict', path='/')
        return csrf(token)

    def check_csrf(request):
        if request.headers.get('origin') != settings.origin or request.headers.get('sec-fetch-site') == 'cross-site':
            raise HTTPException(403, 'Invalid request origin')
        session(request)
        supplied = request.headers.get('x-csrf-token', '')
        if not hmac.compare_digest(supplied.encode(), csrf(request.cookies[cookie_name]).encode()):
            raise HTTPException(403, 'Invalid CSRF token')

    @app.middleware('http')
    async def security(request, call_next):
        try:
            if request.url.scheme != 'https':
                raise HTTPException(400, 'HTTPS required')
            if request.headers.get('sec-fetch-site') == 'cross-site':
                raise HTTPException(403, 'Invalid request origin')
            limit('ip:' + (request.client.host if request.client else 'unknown'), settings.rate_limit, 60)
            if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
                if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
                    raise HTTPException(415, 'JSON required')
                # Cap actual streamed bytes, including requests without Content-Length.
                size = 0
                chunks = []
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > 4096:
                        raise HTTPException(413, 'Request body too large')
                    chunks.append(chunk)
                request._body = b''.join(chunks)
                check_csrf(request)
            response = await call_next(request)
        except HTTPException as error:
            response = JSONResponse({'detail': error.detail}, error.status_code, headers=error.headers)
        response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                                 'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'",
                                 'Referrer-Policy': 'no-referrer'})
        return response

    from .operation_lock import OperationBusy

    @app.exception_handler(OperationBusy)
    async def operation_busy(request, exc):
        return JSONResponse({'detail': 'Operation busy; retry'}, status_code=409, headers={'Retry-After':'1'})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Never echo passwords or Pydantic's input fields.
        return JSONResponse({'detail': 'Invalid credentials format'}, status_code=422)

    @app.get('/api/auth/csrf')
    def get_csrf(request: Request, response: Response):
        row = session(request, required=False)
        token = csrf(request.cookies[cookie_name]) if row else issue(response, request, None)
        return {'csrf_token': token}

    @app.post('/api/auth/register', status_code=201)
    def register(body: Registration, request: Request, response: Response):
        limit('register:' + request.client.host, 5, 900)
        password_hash = HASHER.hash(body.password)
        user_id = secrets.token_hex(16)
        try:
            with connection(settings) as db:
                db.execute('INSERT INTO users VALUES (?, ?, ?, ?)', (user_id, body.email, password_hash, int(clock())))
        except sqlite3.IntegrityError:
            raise HTTPException(409, 'Registration unavailable for this email')
        token = issue(response, request, user_id)
        return {'user': {'id': user_id, 'email': body.email}, 'csrf_token': token}

    @app.post('/api/auth/login')
    def login(body: Credentials, request: Request, response: Response):
        limit('login-account:' + body.email, 10, 900)
        limit('login-ip:' + request.client.host, 20, 900)
        with connection(settings) as db:
            row = db.execute('SELECT * FROM users WHERE email=?', (body.email,)).fetchone()
        try:
            HASHER.verify(row['password_hash'] if row else dummy_hash, body.password)
        except (VerificationError, InvalidHashError):
            raise HTTPException(401, 'Invalid email or password')
        if not row:
            raise HTTPException(401, 'Invalid email or password')
        if HASHER.check_needs_rehash(row['password_hash']):
            with connection(settings) as db:
                db.execute('UPDATE users SET password_hash=? WHERE id=?', (HASHER.hash(body.password), row['id']))
        token = issue(response, request, row['id'])
        return {'user': {'id': row['id'], 'email': row['email']}, 'csrf_token': token}

    @app.get('/api/auth/me')
    def me(request: Request):
        row = session(request)
        if not row['user_id']:
            raise HTTPException(401, 'Authentication required')
        with connection(settings) as db:
            user = db.execute('SELECT id, email FROM users WHERE id=?', (row['user_id'],)).fetchone()
            db.execute('UPDATE sessions SET last_seen=? WHERE token_hash=?', (int(clock()), row['token_hash']))
        return {'user': dict(user)}

    @app.post('/api/auth/logout', status_code=204)
    def logout(request: Request, response: Response):
        with connection(settings) as db:
            db.execute('DELETE FROM sessions WHERE token_hash=?', (digest(request.cookies[cookie_name]),))
        response.delete_cookie(cookie_name, path='/', secure=True, httponly=True, samesite='strict')
        return None

    def authenticated_user(request: Request):
        row = session(request)
        if not row['user_id']:
            raise HTTPException(401, 'Authentication required')
        with connection(settings) as db:
            db.execute('UPDATE sessions SET last_seen=? WHERE token_hash=?', (int(clock()), row['token_hash']))
        return row['user_id']

    from .run_service import RunService
    from .run_routes import run_router
    from .creation_service import CreationService
    from .conversations import router
    app.include_router(router(settings, connection, authenticated_user))
    app.include_router(run_router(settings, connection, authenticated_user, session))
    return app
