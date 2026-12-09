import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import time
from uuid import uuid4
import httpx
import pytest
from fastapi.testclient import TestClient
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from apps.backend.tests.test_run_contract import ControlledModel,CALLS
from apps.backend.tests.test_conversations import headers,create,ORIGIN,BASE
from apps.backend.auth import Settings,create_app,connection
from apps.backend.private_agentos import secured_agentos
from apps.backend.agentos_client import InternalSettings,AgentOSClient,AGENT_ID,token_for
from apps.backend.run_client import RunRemoteError
from apps.backend.run_service import RunService

@pytest.fixture
def runenv(tmp_path,request):
    settings=Settings(db_path=tmp_path/'app.db',origin=ORIGIN,rate_limit=1000)
    db=SqliteDb(db_file=str(tmp_path/'agno.db'))
    model=getattr(request,"param",ControlledModel)()
    private=secured_agentos([Agent(id=AGENT_ID,name='Fixture',model=model,tools=getattr(model,'fixture_tools',[]),db=db,store_events=True)],db,
                            cfg:=InternalSettings(signing_key='run-tests-'+'x'*40))
    adapter=AgentOSClient(cfg,transport=httpx.ASGITransport(app=private))
    app=create_app(settings,agentos_client=adapter)
    with TestClient(private,base_url=cfg.base_url,client=('127.0.0.1',40000)) as direct:
        with TestClient(app,base_url=ORIGIN) as client:
            jars=[];owners=[];sids=[]
            for email in ['alice@run.test','bob@run.test']:
                client.cookies.clear()
                response=client.post('/api/auth/register',headers=headers(client),json={'email':email,'password':'Long test password 2026'})
                owners.append(response.json()['user']['id']);jars.append(dict(client.cookies))
                conv=create(client);assert conv.status_code==201,conv.text;sids.append(conv.json()['session_id'])
            def user(index):
                client.cookies.clear();client.cookies.update(jars[index]);return client
            yield dict(client=client,user=user,owners=owners,sids=sids,app=app,settings=settings,db=db,direct=direct,cfg=cfg,adapter=adapter)

def path(e,user=0,rid=None):
    return BASE+'/'+e['sids'][user]+'/runs'+('/'+rid if rid else '')

def send(e,user=0,key=None,message='Hello'):
    c=e['user'](user);hdr=headers(c);hdr['Idempotency-Key']=key or str(uuid4())
    return c.post(path(e,user),headers=hdr,json={'message':message})

def settled(e,rid,user=0):
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        response=e['user'](user).get(path(e,user,rid))
        if response.json().get('state') in ('completed','failed','cancelled','uncertain','unrecoverable','paused'):return response.json()
        time.sleep(.02)
    pytest.fail('run did not settle')

def frames(text): return [json.loads(line[6:]) for line in text.splitlines() if line.startswith('data: ')]

def test_end_to_end_stream_journal_final_consistency_and_replay(runenv):
    e=runenv;key=str(uuid4());before=len(CALLS)
    response=send(e,key=key);assert response.status_code==202,response.text
    rid=response.json()['run_id'];final=settled(e,rid)
    assert final['state']=='completed',final
    assert final['content']=='Hola 🌎' and final['verified']
    c=e['user'](0);stream=c.get(path(e,0,rid)+'/events')
    assert stream.status_code==200
    events=frames(stream.text)
    assert ''.join(f['delta'] for f in events if f['type']=='content')=='Hola 🌎'
    assert events[-1]['type']=='completed'
    assert stream.headers['x-accel-buffering']=='no'
    cursor=events[0]['event_id']
    replay=c.get(path(e,0,rid)+'/events',headers={'Last-Event-ID':str(cursor)})
    assert all(f['event_id']>cursor for f in frames(replay.text))
    again=send(e,key=key);assert again.status_code==202 and again.json()['run_id']==rid
    assert len(CALLS)==before+1
    session=c.get(BASE+'/'+e['sids'][0]).json()
    assert session['messages'][-1]['content']==final['content']

@pytest.mark.parametrize('action',['read','events','recover','cancel'])
def test_other_user_and_wrong_session_denied(runenv,action):
    e=runenv;rid=send(e).json()['run_id'];settled(e,rid)
    bob=e['user'](1)
    target=path(e,0,rid)+('' if action=='read' else '/'+action)
    response=bob.get(target) if action in ('read','events') else bob.post(target,headers=headers(bob),json={})
    assert response.status_code==404
    assert bob.get(path(e,1,rid)).status_code==404

def test_no_arbitrary_ids_and_csrf(runenv):
    e=runenv;c=e['user'](0);hdr=headers(c)
    for field in ['user_id','run_id','session_id','background']:
        assert c.post(path(e),headers=hdr,json={'message':'Hi',field:'forged'}).status_code==422
    assert c.post(path(e),json={'message':'Hi'}).status_code==403
    rid=send(e).json()['run_id'];settled(e,rid)
    assert c.post(path(e,0,rid)+'/cancel',json={}).status_code==403
    assert c.get(path(e,0,str(uuid4()))).status_code==404

def test_reused_message_key_different_body_conflicts(runenv):
    e=runenv;key=str(uuid4());rid=send(e,key=key).json()['run_id'];settled(e,rid)
    assert send(e,key=key,message='different').status_code==409

def test_simultaneous_retries_single_invocation(runenv):
    e=runenv;c=e['user'](0);hdr=headers(c);hdr['Idempotency-Key']=str(uuid4());before=len(CALLS)
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses=list(pool.map(lambda _:c.post(path(e),headers=hdr,json={'message':'one'}),range(3)))
    assert all(r.status_code==202 for r in responses)
    assert len({r.json()['run_id'] for r in responses})==1
    rid=responses[0].json()['run_id'];assert settled(e,rid)['state']=='completed'
    assert len(CALLS)==before+1

def test_events_scrub_tool_errors_and_unknown_schemas(runenv):
    e=runenv;service=e['app'].state.runs
    # Reserve without allowing the automatic producer to contact the real adapter.
    original=service.launch;service.launch=lambda rid:None
    response=send(e);rid=response.json()['run_id'];row=service.row(rid)
    index=0
    for name,extra in [('RunStarted',{}),('ToolCallStarted',{'tool':{'tool_name':'duckduckgo_search','tool_args':{'secret':'SECRET'}}}),
                       ('ToolCallError',{'tool':{'tool_name':'calculator'},'error':'SECRET'}),
                       ('FuturePrivateEvent',{'content':'SECRET','traces':'SECRET'}),('RunContent',{'content':'safe'})]:
        service.consume(row,name,{'event':name,'event_index':index,'run_id':rid,'session_id':row['session_id'],'agent_id':AGENT_ID,**extra});index+=1
    service.state(rid,'failed');service.launch=original
    response=e['user'](0).get(path(e,0,rid)+'/events')
    assert 'SECRET' not in response.text and 'FuturePrivateEvent' not in response.text
    assert any(f.get('activity')=='search' for f in frames(response.text))
    assert any(f.get('state')=='failed' for f in frames(response.text))

@pytest.mark.parametrize('status',[429,503])
def test_remote_errors_are_sanitized_and_message_not_resent(runenv,monkeypatch,status):
    import apps.backend.run_service as module
    e=runenv;calls=[]
    async def bad(*args,**kwargs):
        calls.append(kwargs.get('message'))
        raise RunRemoteError(status)
        yield
    monkeypatch.setattr(module,'native_events',bad)
    rid=send(e).json()['run_id'];state=settled(e,rid)
    assert state['state']=='uncertain'
    e['user'](0).post(path(e,0,rid)+'/recover',headers=headers(e['client']),json={})
    time.sleep(.1)
    assert len([x for x in calls if x is not None])==1
    assert calls[-1] is None
    assert 'SECRET' not in e['client'].get(path(e,0,rid)+'/events').text

def test_disconnect_after_native_start_resumes_without_model_duplicate(runenv,monkeypatch):
    import apps.backend.run_service as module
    e=runenv;original=module.native_events;broken=[False];before=len(CALLS)
    async def losing(*args,**kwargs):
        async for name,data in original(*args,**kwargs):
            if not broken[0] and name=='RunContent':
                broken[0]=True;raise RunRemoteError()
            yield name,data
    monkeypatch.setattr(module,'native_events',losing)
    rid=send(e).json()['run_id']
    final=settled(e,rid)
    if final['state']!='completed':
        c=e['user'](0);c.post(path(e,0,rid)+'/recover',headers=headers(c),json={});final=settled(e,rid)
    assert final['state']=='completed',final
    assert final['content']=='Hola 🌎' and len(CALLS)==before+1

def test_cancel_authorized_terminal_repeatable(runenv):
    e=runenv;rid=send(e).json()['run_id'];final=settled(e,rid)
    c=e['user'](0)
    response=c.post(path(e,0,rid)+'/cancel',headers=headers(c),json={})
    assert response.status_code==202
    assert response.json()['state']==final['state']

def test_pending_blocks_delete_and_limits_concurrent_runs(runenv):
    e=runenv;service=e['app'].state.runs;service.launch=lambda rid:None
    rid=send(e).json()['run_id'];c=e['user'](0)
    assert send(e).status_code==409
    assert c.request('DELETE',BASE+'/'+e['sids'][0],headers=headers(c),json={}).status_code==409
    assert c.patch(BASE+'/'+e['sids'][0],headers=headers(c),json={'name':'new'}).status_code==409
    assert service.row(rid)['state']=='pending'

def test_native_start_requires_ledger_and_no_second_submission(runenv):
    e=runenv;service=e['app'].state.runs;service.launch=lambda rid:None
    rid=send(e).json()['run_id'];row=service.row(rid)
    auth={'Authorization':'Bearer '+token_for(e['cfg'].signing_key,e['owners'][0],run=True)}
    body={'message':row['message'],'run_id':rid,'session_id':row['session_id'],'stream':'true','background':'true'}
    assert e['direct'].post('/agents/finanzas-ai/runs',headers=auth,data=body).status_code==409
    with connection(e['settings']) as db:db.execute('UPDATE message_runs SET sent=1 WHERE run_id=?',(rid,))
    assert e['direct'].post('/agents/finanzas-ai/runs',headers=auth,data=body).status_code==200
    assert e['direct'].post('/agents/finanzas-ai/runs',headers=auth,data=body).status_code==409


def test_per_user_concurrency_rate_and_stream_bounds(runenv):
    e=runenv;c=e['user'](0);service=e['app'].state.runs;service.launch=lambda rid:None
    fixed=int(time.time());service.clock=lambda:fixed
    rid=send(e).json()['run_id']
    another=create(c).json()['session_id'];third=create(c).json()['session_id']
    def post_to(sid):return c.post(BASE+'/'+sid+'/runs',headers=headers(c),json={'message':'Hi'})
    second=post_to(another);assert second.status_code==202
    assert post_to(third).status_code==429
    service.state(rid,'failed');service.state(second.json()['run_id'],'failed')
    for _ in range(8):
        response=send(e);assert response.status_code==202
        service.state(response.json()['run_id'],'failed')
    assert send(e).status_code==429
    assert c.get(path(e,0,rid)+'/events',headers={'Last-Event-ID':'999'}).status_code==409
    service.readers[e['owners'][0]]=2
    assert c.get(path(e,0,rid)+'/events').status_code==429
    service.readers[e['owners'][0]]=0


def test_duration_and_unrecoverable_do_not_resend(runenv):
    e=runenv;service=e['app'].state.runs;original=service.launch;service.launch=lambda rid:None
    rid=send(e).json()['run_id']
    with connection(e['settings']) as db:db.execute('UPDATE message_runs SET created_at=? WHERE run_id=?',(int(time.time())-200,rid))
    service.launch=original
    c=e['user'](0);c.post(path(e,0,rid)+'/recover',headers=headers(c),json={})
    final=settled(e,rid)
    assert final['state']=='failed' and final['error']=='expired_before_send'
    assert service.row(rid)['sent']==0


class SlowModel(ControlledModel):
    async def ainvoke_stream(self,*args,**kwargs):
        from agno.models.response import ModelResponse
        CALLS.append('slow')
        for _ in range(100):
            await asyncio.sleep(.05)
            yield ModelResponse(role='assistant',content='visible ')


@pytest.mark.skipif(__import__('os').getenv('RUN_LOCAL_HTTP_TESTS')!='1',reason='Temporary TCP integration')
@pytest.mark.parametrize('runenv',[SlowModel],indirect=True)
@pytest.mark.parametrize('drop',[False,True])
def test_real_tcp_progressive_stream_and_active_cancellation(runenv,monkeypatch,drop):
    import socket,threading,uvicorn
    e=runenv;sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(e['direct'].app,log_level='critical',access_log=False,lifespan='off',timeout_graceful_shutdown=1))
    thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
    deadline=time.monotonic()+3
    while not server.started and time.monotonic()<deadline:time.sleep(.01)
    assert server.started
    adapter=AgentOSClient(InternalSettings(base_url=f'http://127.0.0.1:{port}',signing_key=e['cfg'].signing_key))
    old=e['app'].state.agentos;e['app'].state.agentos=adapter
    observed=[]
    async def observe(response): observed.append((response.request.url.path,response.status_code))
    adapter.http.event_hooks={'response':[observe]}
    if drop:
        import apps.backend.run_service as module
        original=module.native_events;lost=[False]
        async def disconnecting(*args,**kwargs):
            source=original(*args,**kwargs)
            try:
                async for name,data in source:
                    if not lost[0] and name=='RunContent':
                        lost[0]=True
                        await source.aclose()  # Actually close the active TCP SSE response.
                        raise RunRemoteError()
                    yield name,data
            finally: await source.aclose()
        monkeypatch.setattr(module,'native_events',disconnecting)
    before=len(CALLS)
    try:
        rid=send(e).json()['run_id'];deadline=time.monotonic()+3
        recovered=False
        while time.monotonic()<deadline:
            value=e['user'](0).get(path(e,0,rid)).json()
            if drop and value['state']=='uncertain' and not recovered:
                recovered=True;c=e['user'](0);c.post(path(e,0,rid)+'/recover',headers=headers(c),json={})
            if value['content']:break
            time.sleep(.02)
        assert value['content'] and value['state']=='active',(value,observed)
        if drop: assert recovered and lost[0]
        bob=e['user'](1)
        assert bob.post(path(e,0,rid)+'/cancel',headers=headers(bob),json={}).status_code==404
        alice=e['user'](0)
        assert alice.post(path(e,0,rid)+'/cancel',headers=headers(alice),json={}).status_code==202
        final=settled(e,rid)
        assert final['state']=='cancelled',final
        assert len(CALLS)==before+1
    finally:
        e['client'].portal.call(e['app'].state.runs.close)
        e['client'].portal.call(adapter.close)
        e['app'].state.agentos=old
        server.should_exit=True;thread.join(4);sock.close()
        assert not thread.is_alive()


def test_persisted_final_recovers_after_collector_restart(runenv,monkeypatch):
    e=runenv;service=e['app'].state.runs;original=service.reconcile;before=len(CALLS)
    async def crash(row):raise RuntimeError('simulated collector interruption')
    monkeypatch.setattr(service,'reconcile',crash)
    rid=send(e).json()['run_id'];assert settled(e,rid)['state']=='unrecoverable'
    monkeypatch.setattr(service,'reconcile',original)
    fresh=RunService(e['settings'],connection,lambda:e['adapter'])
    asyncio.run(fresh.produce(rid))
    assert fresh.row(rid)['state']=='completed' and fresh.row(rid)['verified']==1
    assert len(CALLS)==before+1


def failing_tool()->str:
    """A deliberately failing test-only tool."""
    raise RuntimeError('PRIVATE_TOOL_SECRET')

class ToolModel(ControlledModel):
    fixture_tools=[failing_tool]
    async def ainvoke_stream(self,messages,*args,**kwargs):
        from agno.models.response import ModelResponse
        CALLS.append('tool-response')
        if any(m.role=='tool' for m in messages):
            yield ModelResponse(role='assistant',content='La herramienta falló; respuesta controlada.')
        else:
            yield ModelResponse(role='assistant',tool_calls=[{'id':'controlled-call','type':'function','function':{'name':'failing_tool','arguments':'{}'}}])

@pytest.mark.parametrize('runenv',[ToolModel],indirect=True)
def test_real_agno_tool_failure_is_not_exposed(runenv,capsys,caplog):
    e=runenv;rid=send(e).json()['run_id'];final=settled(e,rid)
    assert final['state']=='completed',final
    response=e['user'](0).get(path(e,0,rid)+'/events')
    assert 'PRIVATE_TOOL_SECRET' not in response.text
    tools=[f for f in frames(response.text) if f['type']=='tool']
    assert any(f['state']=='started' for f in tools)
    assert any(f['state']=='failed' for f in tools)
    assert 'PRIVATE_TOOL_SECRET' not in capsys.readouterr().out+caplog.text


def test_schema4_migration_preserves_prior_rows(tmp_path):
    from apps.backend.auth import upgrade_phase3,upgrade_phase3r,upgrade_phase4
    config=Settings(db_path=tmp_path/'app.db');owner='a'*32;sid=str(uuid4())
    with connection(config) as db:
        db.executescript('CREATE TABLE users(id TEXT PRIMARY KEY); CREATE TABLE sessions(token_hash TEXT PRIMARY KEY,user_id TEXT); PRAGMA user_version=1;')
        db.execute('INSERT INTO users VALUES(?)',(owner,));db.execute('INSERT INTO sessions VALUES(?,?)',('auth-sentinel',owner))
    upgrade_phase3(config);upgrade_phase3r(config)
    with connection(config) as db:db.execute('INSERT INTO conversation_links VALUES(?,?,?,?,1,1)',(sid,owner,AGENT_ID,'active'))
    upgrade_phase4(config);upgrade_phase4(config)
    with connection(config) as db:
        assert db.execute('SELECT * FROM users').fetchone()[0]==owner
        assert db.execute('SELECT token_hash FROM sessions').fetchone()[0]=='auth-sentinel'
        assert db.execute('SELECT state FROM conversation_links WHERE session_id=?',(sid,)).fetchone()[0]=='active'
        assert db.execute('SELECT count(*) FROM message_runs').fetchone()[0]==0
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_event_dedup_identity_and_content_limits(runenv):
    e=runenv;service=e['app'].state.runs;service.launch=lambda rid:None
    rid=send(e).json()['run_id'];row=service.row(rid)
    data={'event':'RunContent','event_index':0,'run_id':rid,'session_id':row['session_id'],'agent_id':AGENT_ID,'content':'one'}
    service.consume(row,'RunContent',data);service.consume(row,'RunContent',data)
    assert service.row(rid)['content']=='one'
    with pytest.raises(RunRemoteError):service.consume(row,'RunContent',{**data,'run_id':str(uuid4()),'event_index':1})
    with pytest.raises(RunRemoteError):service.consume(row,'RunContent',{**data,'content':'x'*65537,'event_index':1})
    service.state(rid,'failed')


def test_cancel_before_remote_claim_blocks_late_execution(runenv):
    e=runenv;service=e['app'].state.runs;service.launch=lambda rid:None
    rid=send(e).json()['run_id'];row=service.row(rid)
    with connection(e['settings']) as db:db.execute('UPDATE message_runs SET sent=1 WHERE run_id=?',(rid,))
    c=e['user'](0);cancel=c.post(path(e,0,rid)+'/cancel',headers=headers(c),json={})
    assert cancel.status_code==202 and cancel.json()['state']=='cancelled'
    auth={'Authorization':'Bearer '+token_for(e['cfg'].signing_key,e['owners'][0],run=True)}
    response=e['direct'].post('/agents/finanzas-ai/runs',headers=auth,data={'message':row['message'],'session_id':row['session_id'],'run_id':rid,'stream':'true','background':'true'})
    assert response.status_code==409
    assert service.row(rid)['remote_claimed']==0


def test_private_logging_fresh_process_has_no_tool_details():
    import subprocess,sys
    code="from apps.backend.private_logging import install_private_logging; install_private_logging(); from agno.utils.log import log_info,log_error; log_info('PRIVATE_LOG_SECRET',center=True); log_error('PRIVATE_LOG_SECRET',exc_info=True); print('initialized')"
    result=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True,timeout=5)
    assert result.returncode==0
    assert 'initialized' in result.stdout
    assert 'PRIVATE_LOG_SECRET' not in result.stdout+result.stderr


def test_cancellation_during_preflight_cannot_be_overwritten(runenv,monkeypatch):
    import threading
    e=runenv;started=threading.Event();release=threading.Event();original=e['adapter'].get
    before=len(CALLS)
    async def preflight(*args):
        started.set()
        assert await asyncio.to_thread(release.wait,3)
        return await original(*args)
    monkeypatch.setattr(e['adapter'],'get',preflight)
    rid=send(e).json()['run_id'];assert started.wait(3)
    try:
        c=e['user'](0);response=c.post(path(e,0,rid)+'/cancel',headers=headers(c),json={})
        assert response.json()['state']=='cancelled'
    finally:release.set()
    time.sleep(.1)
    row=e['app'].state.runs.row(rid)
    assert row['state']=='cancelled' and row['remote_claimed']==0
    assert len(CALLS)==before
