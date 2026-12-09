"""Private AgentOS entry point. Does not load legacy code until the factory is invoked."""
from importlib.metadata import version
import re
import os
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse
from starlette.datastructures import MutableHeaders

from .agentos_client import AGENT_ID, AUDIENCE, ISSUER, PRIVATE_CONTRACT, InternalSettings


class PrivatePerimeter:
    """ASGI perimeter: covers WebSockets too and does not buffer future SSE responses."""
    def __init__(self, app, signing_key, ledger_path):
        self.app = app
        self.signing_key = signing_key
        self.ledger_path = Path(ledger_path)

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'websocket':
            await send({'type': 'websocket.close', 'code': 1008})
            return
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        path, method = request.url.path, request.method
        run_route=re.fullmatch(r'/agents/finanzas-ai/runs(?:/([0-9a-f-]{36})(?:/(resume|cancel))?)?',path)
        run_allowed=bool(run_route and ((method=='POST' and (run_route[1] is None or run_route[2] in ('resume','cancel'))) or (method=='GET' and run_route[1] and not run_route[2])))
        allowed = run_allowed or ((method == 'GET' and path in ('/internal/contract', '/agents/' + AGENT_ID, '/sessions'))
                   or (method == 'POST' and path == '/sessions')
                   or (method == 'GET' and re.fullmatch(r'/sessions/[0-9a-f-]{36}', path))
                   or (method == 'POST' and re.fullmatch(r'/sessions/[0-9a-f-]{36}/rename', path)))
        forbidden = (request.client is None or request.client.host not in ('127.0.0.1', '::1')
                     or request.headers.get('origin') is not None
                     or request.headers.get('sec-fetch-site') is not None)
        if forbidden or not allowed:
            status = 403 if forbidden else 404
            response = JSONResponse({'detail': 'Forbidden' if forbidden else 'Not found'},
                                    status_code=status, headers={'Cache-Control': 'no-store'})
            await response(scope, receive, send)
            return

        from .jwt_policy import validate_internal_jwt, InvalidInternalJWT, ForbiddenInternalScopes
        auth = request.headers.getlist('authorization')
        try:
            if len(auth) != 1 or not auth[0].startswith('Bearer '):
                raise InvalidInternalJWT()
            claims = validate_internal_jwt(auth[0][7:], self.signing_key)
        except (InvalidInternalJWT, ForbiddenInternalScopes) as error:
            status = 403 if isinstance(error, ForbiddenInternalScopes) else 401
            response = JSONResponse({'detail': 'Forbidden' if status == 403 else 'Invalid authentication'},
                                    status_code=status, headers={'Cache-Control': 'no-store'})
            await response(scope, receive, send)
            return

        if run_allowed:
            if 'agents:finanzas-ai:run' not in claims['scopes']:
                await JSONResponse({'detail':'Forbidden'},status_code=403)(scope,receive,send)
                return
            body=b''
            form={}
            if method=='POST' and run_route[2]!='cancel':
                if request.headers.get('content-type','').split(';')[0]!='application/x-www-form-urlencoded':
                    await JSONResponse({'detail':'Invalid request'},status_code=415)(scope,receive,send);return
                while True:
                    packet=await receive()
                    if packet['type']=='http.disconnect': return
                    body+=packet.get('body',b'')
                    if len(body)>16384:
                        await JSONResponse({'detail':'Invalid request'},status_code=413)(scope,receive,send);return
                    if not packet.get('more_body'): break
                try:
                    parsed=parse_qs(body.decode('utf-8'),strict_parsing=True)
                    if any(len(v)!=1 for v in parsed.values()): raise ValueError()
                    form={k:v[0] for k,v in parsed.items()}
                except (ValueError,UnicodeDecodeError):
                    await JSONResponse({'detail':'Invalid request'},status_code=422)(scope,receive,send);return
                original_receive=receive
                delivered=False
                async def replay_body():
                    nonlocal delivered
                    if not delivered:
                        delivered=True;return {'type':'http.request','body':body,'more_body':False}
                    return await original_receive()
                receive=replay_body
            sid=form.get('session_id') if form else request.query_params.get('session_id')
            rid=run_route[1] or form.get('run_id')
            try:
                with sqlite3.connect(self.ledger_path.as_uri()+'?mode=rw',uri=True) as ledger:
                    row=ledger.execute("SELECT r.message,r.remote_claimed,r.state FROM message_runs r JOIN conversation_links l ON l.session_id=r.session_id WHERE r.run_id=? AND r.session_id=? AND r.owner_id=? AND r.agent_id=? AND l.owner_id=r.owner_id AND l.agent_id=r.agent_id AND l.state='active'",(rid,sid,claims['sub'],AGENT_ID)).fetchone()
                    if row is None:
                        await JSONResponse({'detail':'Not found'},status_code=404)(scope,receive,send);return
                    if run_route[1] is None:
                        if (set(form)!={'message','session_id','run_id','stream','background'} or form.get('message')!=row[0]
                            or form.get('stream')!='true' or form.get('background')!='true'):
                            await JSONResponse({'detail':'Invalid request'},status_code=422)(scope,receive,send);return
                        claimed=ledger.execute("UPDATE message_runs SET remote_claimed=1 WHERE run_id=? AND remote_claimed=0 AND sent=1 AND state IN ('pending','active','cancelling')",(rid,)).rowcount
                        if claimed!=1:
                            await JSONResponse({'detail':'Already submitted'},status_code=409)(scope,receive,send);return
            except sqlite3.Error:
                await JSONResponse({'detail':'Service unavailable'},status_code=503)(scope,receive,send);return

        async def filtered_send(message):
            if message['type'] == 'http.response.start':
                headers = MutableHeaders(scope=message)
                for key in list(headers):
                    if key.startswith('access-control-'):
                        del headers[key]
                headers['Cache-Control'] = 'no-store'
            await send(message)
        if method == 'POST' and path.endswith('/rename'):
            from .operation_lock import operation_lock, OperationBusy
            sid = path.split('/')[2]
            try:
                # Shared fence with BFF deletion. It survives a client timeout while Agno is still working.
                async with operation_lock(SimpleNamespace(db_path=self.ledger_path), 'remote-session:' + sid):
                    with sqlite3.connect(self.ledger_path.as_uri() + '?mode=ro', uri=True) as ledger:
                        row = ledger.execute("SELECT 1 FROM conversation_links WHERE session_id=? AND owner_id=? AND agent_id=? AND state='active'", (sid,claims['sub'],AGENT_ID)).fetchone()
                    if row is None:
                        await JSONResponse({'detail':'Not found'},status_code=404)(scope,receive,send)
                        return
                    await self.app(scope, receive, filtered_send)
            except OperationBusy:
                await JSONResponse({'detail':'Operation busy'},status_code=409)(scope,receive,send)
            except sqlite3.Error:
                await JSONResponse({'detail':'Service unavailable'},status_code=503)(scope,receive,send)
            return
        await self.app(scope, receive, filtered_send)


def check_runtime():
    if any(os.getenv(name) for name in ('JWT_VERIFICATION_KEY', 'JWT_JWKS_FILE', 'OS_SECURITY_KEY')):
        raise RuntimeError('Private AgentOS requires an isolated AGENTOS_SIGNING_KEY configuration')
    if version('agno') != '3.1.8':
        raise RuntimeError('This integration requires Agno 3.1.8')


def secured_agentos(agents, db, settings):
    """Construct the real Agno middleware, with JWT identity and row scoping enabled."""
    check_runtime()
    from .private_logging import install_private_logging
    install_private_logging()
    from agno.os import AgentOS
    from agno.os.authz import Authorization
    from agno.os.settings import AgnoAPISettings
    os_app = AgentOS(agents=agents, db=db, user_isolation=True,
                     authorization=Authorization(verification_keys=[settings.signing_key],
                         algorithm='HS256', verify_audience=True, audience=AUDIENCE, issuer=ISSUER,
                         excluded_route_paths=[]),
                     settings=AgnoAPISettings(docs_enabled=False, os_security_key=None),
                     telemetry=False, scheduler=False, auto_provision_dbs=False)
    app = os_app.get_app()

    @app.get('/internal/contract', include_in_schema=False)
    async def contract(request: Request):
        if (not getattr(request.state, 'authenticated', False)
                or not getattr(request.state, 'user_isolation_enabled', False)
                or not re.fullmatch('[0-9a-f]{32}', getattr(request.state, 'user_id', '') or '')):
            raise HTTPException(403, 'Forbidden')
        return dict(PRIVATE_CONTRACT)

    ledger = Path(db.db_file).resolve().parent / 'app.db' if getattr(db,'db_file',None) else Path(__file__).resolve().parents[2] / 'app.db'
    app.add_middleware(PrivatePerimeter, signing_key=settings.signing_key, ledger_path=ledger)
    return app


def create_private_app():
    from .startup import require_safe_launcher
    require_safe_launcher()
    settings = InternalSettings.from_env()  # Fail before importing legacy code if the key is absent.
    check_runtime()
    from .private_logging import install_private_logging
    install_private_logging()
    # Existing model/tools/knowledge/financial instructions are reused without edits.
    from agentos import agente, db
    return secured_agentos([agente], db, settings)
