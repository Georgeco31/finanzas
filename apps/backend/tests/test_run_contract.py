"""Installed Agno contract experiments; no external model, tools or production data."""
from dataclasses import dataclass
from uuid import uuid4
import asyncio
import json
from fastapi.testclient import TestClient
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.session.agent import AgentSession
from agno.os import AgentOS
from agno.os.authz import Authorization
from apps.backend.agentos_client import AUDIENCE,ISSUER,AGENT_ID,token_for
import jwt

CALLS=[]
@dataclass
class ControlledModel(Model):
    id: str='controlled-local'
    name: str='Controlled'
    provider: str='fixture'
    def invoke(self,*a,**kw): return ModelResponse(role='assistant',content='Hola 🌎')
    async def ainvoke(self,*a,**kw):
        CALLS.append('invoke'); return self.invoke()
    def invoke_stream(self,*a,**kw):
        yield ModelResponse(role='assistant',content='Hola 🌎')
    async def ainvoke_stream(self,*a,**kw):
        CALLS.append('stream')
        for text in ['Hola ','🌎']:
            await asyncio.sleep(0.01)
            yield ModelResponse(role='assistant',content=text)
    def _parse_provider_response(self,response,**kw): return response
    def _parse_provider_response_delta(self,response): return response


def test_real_agno_background_stream_and_resume(tmp_path):
    key='contract-only-'+'x'*40; owner='a'*32; sid=str(uuid4()); rid=str(uuid4())
    db=SqliteDb(db_file=str(tmp_path/'agno.db'))
    db.upsert_session(AgentSession(session_id=sid,agent_id=AGENT_ID,user_id=owner,created_at=1))
    agent=Agent(id=AGENT_ID,name='Fixture',db=db,model=ControlledModel(),store_events=True)
    app=AgentOS(agents=[agent],db=db,user_isolation=True,telemetry=False,
        authorization=Authorization(verification_keys=[key],algorithm='HS256',verify_audience=True,audience=AUDIENCE,issuer=ISSUER)).get_app()
    claims=jwt.decode(token_for(key,owner),options={'verify_signature':False});claims['scopes']=['agents:finanzas-ai:read','agents:finanzas-ai:run']
    auth={'Authorization':'Bearer '+jwt.encode(claims,key,algorithm='HS256')}
    before=len(CALLS)
    with TestClient(app) as client:
        r=client.post('/agents/finanzas-ai/runs',headers=auth,data={'message':'hi','session_id':sid,'run_id':rid,'stream':'true','background':'true'})
        assert r.status_code==200,r.text
        frames=[json.loads(line[6:]) for line in r.text.splitlines() if line.startswith('data: ')]
        assert any(f.get('event')=='RunCompleted' for f in frames),r.text
        assert all(f.get('run_id')==rid for f in frames)
        assert all(type(f.get('event_index')) is int for f in frames)
        started=next(f for f in frames if f['event']=='RunStarted')
        replay=client.post(f'/agents/finanzas-ai/runs/{rid}/resume',headers=auth,data={'session_id':sid,'last_event_index':started['event_index']})
        assert replay.status_code==200,replay.text
        replayed=[json.loads(line[6:]) for line in replay.text.splitlines() if line.startswith('data: ')]
        assert any(f.get('event')=='RunCompleted' for f in replayed)
        assert all(f['event_index']>started['event_index'] for f in replayed if 'event_index' in f)
        final=client.get(f'/agents/finanzas-ai/runs/{rid}',headers=auth,params={'session_id':sid})
        assert final.status_code==200,final.text
        assert final.json()['content']=='Hola 🌎'
        assert len(CALLS)==before+1
