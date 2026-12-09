"""Only for browser tests: real Agno 3.1.8 APIs, controlled model, temporary schema migration.
No imports from agentos.py, Gemini, knowledge or production databases. Ctrl+C removes fixture.
"""
from pathlib import Path
from dataclasses import dataclass
import argparse,asyncio,json,secrets,socket,sqlite3,subprocess,sys,tempfile,threading,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.session.agent import AgentSession
from agno.models.response import ModelResponse
from apps.backend.tests.test_run_contract import ControlledModel
from apps.backend.auth import Settings,connection,upgrade_phase3,upgrade_phase3r,upgrade_phase4,upgrade_phase4r,create_app
from apps.backend.agentos_client import InternalSettings,AgentOSClient,AGENT_ID
from apps.backend.private_agentos import secured_agentos

ANSWER='''## Un punto de partida claro

La respuesta usa un modelo controlado para comprobar la interfaz; no es una recomendación financiera.

| Concepto | Importe mensual | Proporción |
|:--|--:|--:|
| Ingresos | $2.000,00 | 100 % |
| Gastos | $1.200,00 | 60 % |
| Ahorro | $800,00 | 40 % |

El interés compuesto se expresa como $A=P(1+r)^n$.

$$A = 1000(1+0.05)^2 = 1102.50$$

```python
ahorro = ingresos - gastos
```

1. Revisa los supuestos de tu cálculo.
2. Contrasta el resultado antes de decidir.

[Referencia de la prueba](https://example.com)

<script>window.__unsafe = true</script>

[Enlace inseguro](javascript:alert(1))
'''
def calculate_fixture(value:int)->str:
    """Controlled calculation for the browser security test."""
    time.sleep(.15)
    return 'TOOL_PRIVATE_DETAILS value='+str(value)

@dataclass
class Model(ControlledModel):
    root: Path = Path('.')
    async def ainvoke_stream(self,messages,*args,**kwargs):
        last_index=max((i for i,m in enumerate(messages) if m.role=='user'),default=-1)
        after_tool=any(m.role=='tool' for m in messages[last_index+1:])
        if not after_tool:
            with (self.root/'invocations').open('a') as f:f.write('invoke\n')
        last=next((str(m.content) for m in reversed(messages) if m.role=='user'),'')
        if 'HERRAMIENTA_CONTROLADA' in last and not after_tool:
            yield ModelResponse(role='assistant',tool_calls=[{'id':'browser-fixture-tool','type':'function','function':{'name':'calculate_fixture','arguments':'{"value":123}'}}])
            return
        if 'FALLO_CONTROLADO' in last:raise RuntimeError('PRIVATE_FIXTURE_SECRET')
        if 'BLOQUEO_CONTROLADO' in last:await asyncio.sleep(20)
        text=ANSWER+('\n\n'+('Texto de lectura prolongada. '*60) if 'LARGO_CONTROLADO' in last else '')
        for i in range(0,len(text),24):
            await asyncio.sleep(.035)
            yield ModelResponse(role='assistant',content=text[i:i+24])

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=9443);args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='finanzas-phase5-') as tmp:
        root=Path(tmp)
        # Dedicated, short-lived CA and separate localhost server identity. No OS trust changes.
        def openssl(*arguments):
            subprocess.run(['openssl',*arguments],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        openssl('req','-x509','-newkey','rsa:2048','-nodes','-keyout',str(root/'ca-key.pem'),'-out',str(root/'ca.pem'),'-days','2','-subj','/CN=Finanzas disposable test CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign')
        openssl('req','-new','-newkey','rsa:2048','-nodes','-keyout',str(root/'key.pem'),'-out',str(root/'server.csr'),'-subj','/CN=localhost')
        (root/'server.ext').write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n')
        openssl('x509','-req','-in',str(root/'server.csr'),'-CA',str(root/'ca.pem'),'-CAkey',str(root/'ca-key.pem'),'-CAcreateserial','-out',str(root/'cert.pem'),'-days','1','-sha256','-extfile',str(root/'server.ext'))
        for key in ('ca-key.pem','key.pem'):(root/key).chmod(0o600)
        settings=Settings(db_path=root/'app.db',origin='https://localhost:'+str(args.port),rate_limit=10000,reconcile_enabled=True)
        with connection(settings) as db:
            db.executescript('CREATE TABLE users(id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE,password_hash TEXT NOT NULL,created_at INTEGER NOT NULL); CREATE TABLE sessions(token_hash TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),created_at INTEGER NOT NULL,expires_at INTEGER NOT NULL,last_seen INTEGER NOT NULL); CREATE TABLE rate_limits(key TEXT PRIMARY KEY,hits INTEGER NOT NULL,expires_at INTEGER NOT NULL); PRAGMA user_version=1;')
        upgrade_phase3(settings);upgrade_phase3r(settings);upgrade_phase4(settings)
        with connection(settings) as db:
            with sqlite3.connect(root/'before-schema5.db') as backup:db.backup(backup)
        upgrade_phase4r(settings) # Explicit controlled migration before any integration request.
        (root/'clock-offset').write_text('0')
        def clock():return time.time()+float((root/'clock-offset').read_text())
        db=SqliteDb(db_file=str(root/'agno.db'));legacy=[]
        from uuid import uuid4
        for i in range(7):
            sid=str(uuid4());legacy.append(sid);db.upsert_session(AgentSession(session_id=sid,agent_id=AGENT_ID,user_id=None,session_data={'session_name':f'Legacy {i}'},created_at=1))
        cfg=InternalSettings(signing_key=secrets.token_urlsafe(48))
        private=secured_agentos([Agent(id=AGENT_ID,name='Fixture',model=Model(root=root),tools=[calculate_fixture],db=db,store_events=True)],db,cfg)
        sock=socket.socket();sock.bind(('127.0.0.1',0));native_port=sock.getsockname()[1]
        native=uvicorn.Server(uvicorn.Config(private,log_level='critical',access_log=False))
        thread=threading.Thread(target=lambda:native.run(sockets=[sock]),daemon=True);thread.start()
        end=time.monotonic()+5
        while not native.started and time.monotonic()<end:time.sleep(.02)
        if not native.started:raise RuntimeError('Temporary AgentOS failed to start')
        adapter=AgentOSClient(InternalSettings(base_url=f'http://127.0.0.1:{native_port}',signing_key=cfg.signing_key))
        public=create_app(settings,agentos_client=adapter,clock=clock)
        (root/'fixture.json').write_text(json.dumps({'root':str(root),'backend_origin':settings.origin,'certificate':str(root/'cert.pem'),'ca':str(root/'ca.pem'),'key':str(root/'key.pem'),'legacy_ids':legacy,'schema':5}))
        print(json.dumps({'fixture':str(root/'fixture.json'),'backend':settings.origin}),flush=True)
        server=uvicorn.Server(uvicorn.Config(public,host='127.0.0.1',port=args.port,ssl_keyfile=str(root/'key.pem'),ssl_certfile=str(root/'cert.pem'),log_level='critical',access_log=False))
        try:server.run()
        finally:native.should_exit=True;thread.join(4);sock.close()
if __name__=='__main__':main()
