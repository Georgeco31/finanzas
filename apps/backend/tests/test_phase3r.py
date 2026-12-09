"""Regression tests for A-D. All persistence and financial API calls use temporary data."""
import asyncio
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
from uuid import uuid4

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from apps.backend.tests.test_conversations import environment, headers, create, BASE, ORIGIN
from apps.backend.agentos_client import (AgentOSClient, AgentOSMissing, AgentOSUnavailable, AgentOSNotSent,
                                         AGENT_ID, SCOPES, token_for)
from apps.backend.creation_service import CreationService, MAX_CHECKS
from apps.backend.auth import connection, Settings, upgrade_phase3r, initialize
from apps.backend.startup import UnsafeStartup, require_safe_launcher, verify_private_startup


def claims_for(e):
    return jwt.decode(token_for(e['cfg'].signing_key,e['owners'][0]), options={'verify_signature':False})


def request_token(e, claims, *, algorithm='HS256', key=None):
    token=jwt.encode(claims,key or e['cfg'].signing_key,algorithm=algorithm)
    return e['direct'].get('/internal/contract',headers={'Authorization':'Bearer '+token})


@pytest.mark.parametrize('claim',['exp','sub','aud','iss','scopes','iat','nbf','jti'])
def test_required_claims_cannot_be_omitted(environment,claim):
    e=environment; claims=claims_for(e); claims.pop(claim)
    assert request_token(e,claims).status_code==401


@pytest.mark.parametrize('claim',['exp','sub','aud','iss','scopes','iat','nbf','jti'])
def test_required_claims_cannot_be_empty(environment,claim):
    e=environment; claims=claims_for(e); claims[claim]=[] if claim=='scopes' else ''
    assert request_token(e,claims).status_code==401


@pytest.mark.parametrize('claim,value',[
    ('exp',True),('exp','tomorrow'),('sub',123),('sub','arbitrary-user'),('aud',['finanzas-agentos-private']),
    ('iss','other-issuer'),('scopes','sessions:read'),('scopes',[None]),('nbf',False),('jti','x'),
])
def test_invalid_claim_types_and_values(environment,claim,value):
    e=environment; claims=claims_for(e); claims[claim]=value
    assert request_token(e,claims).status_code==401


@pytest.mark.parametrize('scope',['agent_os:admin','*','sessions:delete','agents:*:run','admin'])
def test_ordinary_receiver_rejects_admin_and_excess_scopes(environment,scope):
    e=environment; claims=claims_for(e); claims['scopes']=SCOPES+[scope]
    assert request_token(e,claims).status_code==403


@pytest.mark.parametrize('kind',['wrong-signature','wrong-algorithm','unsigned','tampered','long-lifetime','future'])
def test_signature_algorithm_and_time_bounds(environment,kind):
    e=environment; claims=claims_for(e)
    if kind=='wrong-signature':
        result=request_token(e,claims,key='wrong-test-key-'+'z'*40)
    elif kind=='wrong-algorithm':
        result=request_token(e,claims,algorithm='HS384')
    elif kind=='unsigned':
        token=jwt.encode(claims,'',algorithm='none')
        result=e['direct'].get('/internal/contract',headers={'Authorization':'Bearer '+token})
    elif kind=='tampered':
        token=token_for(e['cfg'].signing_key,e['owners'][0]); bits=token.split('.')
        bits[2]=('a' if bits[2][0]!='a' else 'b')+bits[2][1:]
        result=e['direct'].get('/internal/contract',headers={'Authorization':'Bearer '+'.'.join(bits)})
    elif kind=='long-lifetime':
        claims['exp']=claims['iat']+3600; result=request_token(e,claims)
    else:
        claims['iat']+=3600; claims['nbf']+=3600; claims['exp']+=3600; result=request_token(e,claims)
    assert result.status_code==401


def test_read_scope_cannot_create_and_anonymous_cannot_read(environment):
    e=environment; claims=claims_for(e); claims['scopes']=['sessions:read']
    token=jwt.encode(claims,e['cfg'].signing_key,algorithm='HS256')
    assert e['direct'].post('/sessions?type=agent',headers={'Authorization':'Bearer '+token},json={'session_id':str(uuid4())}).status_code==403
    assert e['direct'].get('/sessions?type=agent').status_code==401
    assert e['direct'].get('/agents/finanzas-ai',headers={'Authorization':'Bearer '+token}).status_code==403


class FaultRemote:
    def __init__(self,base,mode='healthy'):
        self.base,self.mode=base,mode
        self.calls=0; self.submitted=[]; self.failed_gets=0
    async def close(self): pass
    async def agent(self,*args): return await self.base.agent(*args)
    async def get(self,*args):
        if self.failed_gets:
            self.failed_gets-=1
            raise AgentOSUnavailable()
        return await self.base.get(*args)
    async def rename(self,*args): return await self.base.rename(*args)
    async def create(self,sid,owner,name):
        self.calls+=1
        if self.mode=='preflight': raise AgentOSNotSent()
        if self.mode=='before-commit': raise AgentOSUnavailable()
        self.submitted.append(sid)
        result=await self.base.create(sid,owner,name)
        if self.mode in ('after-commit','lost-response'):
            if self.mode=='lost-response': self.failed_gets=1
            raise AgentOSUnavailable()
        return result


def post_key(client,key,name='Idempotent'):
    hdr=headers(client); hdr['Idempotency-Key']=key
    return client.post(BASE,headers=hdr,json={'name':name})


def install_fault(e,mode):
    fault=FaultRemote(e['app'].state.agentos,mode)
    e['app'].state.agentos=fault
    return fault


def test_key_replay_request_fingerprint_and_user_scope(environment):
    e=environment; fault=install_fault(e,'healthy'); key=str(uuid4())
    first=post_key(e['alice'],key)
    second=post_key(e['alice'],key)
    assert (first.status_code,second.status_code)==(201,200)
    assert first.json()['session_id']==second.json()['session_id']
    assert second.headers['idempotency-replayed']=='true'
    assert post_key(e['alice'],key,'Different request').status_code==409
    other=post_key(e['bob'],key)
    assert other.status_code==201 and other.json()['session_id']!=first.json()['session_id']
    assert len(fault.submitted)==2


def test_idempotency_header_required_and_operation_visibility(environment):
    e=environment; hdr=headers(e['alice']); hdr.pop('Idempotency-Key')
    assert e['alice'].post(BASE,headers=hdr,json={'name':'Missing key'}).status_code==422
    key=str(uuid4()); assert post_key(e['alice'],key).status_code==201
    path=f'/api/agents/finanzas-ai/creation-operations/{key}'
    assert e['alice'].get(path).json()['state']=='active'
    assert e['bob'].get(path).status_code==404
    assert e['bob'].post(path+'/reconcile',headers=headers(e['bob']),json={}).status_code==404
    assert e['alice'].post(path+'/reconcile',json={}).status_code==403


def test_concurrent_identical_creations_have_one_remote_post(environment):
    e=environment; fault=install_fault(e,'healthy'); key=str(uuid4()); hdr=headers(e['alice']); hdr['Idempotency-Key']=key
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses=list(pool.map(lambda _: e['alice'].post(BASE,headers=hdr,json={'name':'Same request'}),range(4)))
    assert sorted(r.status_code for r in responses)==[200,200,200,201]
    assert len({r.json()['session_id'] for r in responses})==1
    assert len(fault.submitted)==1
    with connection(e['settings']) as db:
        assert db.execute('SELECT COUNT(*) FROM creation_operations').fetchone()[0]==1


def test_preflight_failure_retries_same_uuid_without_uncertain_post(environment):
    e=environment; fault=install_fault(e,'preflight'); key=str(uuid4())
    assert post_key(e['alice'],key).status_code==503
    with connection(e['settings']) as db:
        before=db.execute('SELECT * FROM creation_operations').fetchone()
        assert before['state']=='failed' and before['sent']==0
    fault.mode='healthy'
    response=post_key(e['alice'],key)
    assert response.status_code==200
    assert response.json()['session_id']==before['session_id']
    assert fault.submitted==[before['session_id']]


@pytest.mark.parametrize('mode',['after-commit','lost-response'])
def test_remote_commit_with_lost_reply_is_reconciled_without_duplicate(environment,mode):
    e=environment; fault=install_fault(e,mode); key=str(uuid4())
    first=post_key(e['alice'],key)
    if mode=='lost-response': assert first.status_code==503
    else: assert first.status_code==201
    second=post_key(e['alice'],key)
    assert second.status_code==200
    assert fault.calls==1 and fault.submitted==[second.json()['session_id']]
    with connection(e['settings']) as db:
        assert db.execute('SELECT state FROM creation_operations').fetchone()[0]=='active'


def test_uncertain_precommit_failure_never_resubmits_and_is_bounded(environment):
    e=environment; fault=install_fault(e,'before-commit'); key=str(uuid4())
    assert post_key(e['alice'],key).status_code==503
    for _ in range(MAX_CHECKS+1):
        assert post_key(e['alice'],key).status_code==503
    assert fault.calls==1 and fault.submitted==[]
    path=f'/api/agents/finanzas-ai/creation-operations/{key}'
    status=e['alice'].get(path).json()
    assert status['state']=='uncertain' and status['manual_review'] is True
    assert e['alice'].post(path+'/reconcile',headers=headers(e['alice']),json={}).json()['state']=='uncertain'
    assert fault.calls==1
    with connection(e['settings']) as db:
        assert db.execute("SELECT COUNT(*) FROM conversation_links WHERE state='pending'").fetchone()[0]==0


def test_activation_database_failure_recovers_after_restart_without_post(environment,monkeypatch):
    e=environment; fault=install_fault(e,'healthy'); key=str(uuid4())
    original=CreationService.transition; failed=[False]
    def fail_activation(self,row,state,**kwargs):
        if state=='active' and not failed[0]:
            failed[0]=True; raise sqlite3.OperationalError('simulated local activation failure')
        return original(self,row,state,**kwargs)
    monkeypatch.setattr(CreationService,'transition',fail_activation)
    probe=TestClient(e['app'],base_url=ORIGIN,raise_server_exceptions=False); probe.cookies.update(e['alice'].cookies)
    assert post_key(probe,key).status_code==500
    # A fresh service instance reads only the durable state, as after worker restart.
    response=post_key(e['alice'],key)
    assert response.status_code==200 and len(fault.submitted)==1


def test_worker_recovers_uncertain_and_marks_unresolved_for_manual_review(environment):
    e=environment; fault=install_fault(e,'lost-response'); key=str(uuid4())
    assert post_key(e['alice'],key).status_code==503
    with connection(e['settings']) as db: db.execute('UPDATE creation_operations SET next_check=0')
    svc=CreationService(e['settings'],connection,fault)
    asyncio.run(svc.reconcile_due())
    assert e['alice'].get(f'/api/agents/finanzas-ai/creation-operations/{key}').json()['state']=='active'
    assert len(fault.submitted)==1
    # An absent session remains uncertain; the background worker never retries a POST.
    fault.mode='before-commit'; key2=str(uuid4())
    assert post_key(e['alice'],key2).status_code==503
    for _ in range(MAX_CHECKS+1):
        with connection(e['settings']) as db: db.execute("UPDATE creation_operations SET next_check=0 WHERE manual_review=0 AND state='uncertain'")
        asyncio.run(svc.reconcile_due())
    status=e['alice'].get(f'/api/agents/finanzas-ai/creation-operations/{key2}').json()
    assert status['manual_review'] and status['state']=='uncertain'
    assert fault.calls==2


def test_rename_delete_race_is_serialized_and_delete_repeatable(environment):
    e=environment; key=str(uuid4()); response=post_key(e['alice'],key); sid=response.json()['session_id']
    base=e['app'].state.agentos
    started,release=threading.Event(),threading.Event()
    class BlockingRemote(FaultRemote):
        async def rename(self,session_id,owner,name):
            started.set()
            assert await asyncio.to_thread(release.wait,3)
            with connection(e['settings']) as db:
                assert db.execute('SELECT state FROM conversation_links WHERE session_id=?',(sid,)).fetchone()[0]=='active'
            return await base.rename(session_id,owner,name)
    e['app'].state.agentos=BlockingRemote(base)
    rename_headers=headers(e['alice']); delete_headers=headers(e['alice'])
    with ThreadPoolExecutor(max_workers=2) as pool:
        rename=pool.submit(e['alice'].patch,BASE+'/'+sid,headers=rename_headers,json={'name':'Serialized'})
        assert started.wait(3)
        deletion=pool.submit(e['alice'].request,'DELETE',BASE+'/'+sid,headers=delete_headers,json={})
        try:
            with pytest.raises(FutureTimeout): deletion.result(timeout=0.1)
        finally:
            release.set()
        assert rename.result(timeout=4).status_code==200
        assert deletion.result(timeout=4).status_code==204
    assert e['alice'].get(BASE+'/'+sid).status_code==404
    assert e['alice'].patch(BASE+'/'+sid,headers=headers(e['alice']),json={'name':'Too late'}).status_code==404
    assert e['alice'].request('DELETE',BASE+'/'+sid,headers=headers(e['alice']),json={}).status_code==204
    assert post_key(e['alice'],key).status_code==410
    assert e['alice'].get(BASE).json()['conversations']==[]
    assert e['db'].get_session(sid).session_data['session_name']=='Serialized'


def test_delete_wins_no_later_remote_mutation_even_on_outage(environment):
    e=environment; result=create(e['alice']); sid=result.json()['session_id']
    class Unreachable:
        async def close(self): pass
        def __getattr__(self,name): raise AssertionError('Deleted conversations must not contact AgentOS')
    e['app'].state.agentos=Unreachable()
    assert e['alice'].request('DELETE',BASE+'/'+sid,headers=headers(e['alice']),json={}).status_code==204
    assert e['alice'].request('DELETE',BASE+'/'+sid,headers=headers(e['alice']),json={}).status_code==204
    assert e['alice'].patch(BASE+'/'+sid,headers=headers(e['alice']),json={'name':'No'}).status_code==404
    assert e['bob'].request('DELETE',BASE+'/'+sid,headers=headers(e['bob']),json={}).status_code==404


def test_lock_serializes_across_processes(tmp_path):
    from apps.backend.operation_lock import operation_lock
    settings=Settings(db_path=tmp_path/'app.db')
    code="""import asyncio,sys
from pathlib import Path
from apps.backend.auth import Settings
from apps.backend.operation_lock import operation_lock,OperationBusy
async def run():
 try:
  async with operation_lock(Settings(db_path=Path(sys.argv[1])),'shared',timeout=0.1): print('acquired')
 except OperationBusy: print('busy')
asyncio.run(run())
"""
    async def scenario():
        async with operation_lock(settings,'shared'):
            child=subprocess.Popen([sys.executable,'-B','-c',code,str(settings.db_path)],stdout=subprocess.PIPE,text=True)
            out,_=await asyncio.to_thread(child.communicate,timeout=5)
            assert child.returncode==0 and out.strip()=='busy'
        child=subprocess.run([sys.executable,'-B','-c',code,str(settings.db_path)],capture_output=True,text=True,timeout=5)
        assert child.returncode==0 and child.stdout.strip()=='acquired'
    asyncio.run(scenario())


def test_migration_preserves_rows_and_flags_prior_pending(tmp_path):
    from apps.backend.auth import upgrade_phase3
    settings=Settings(db_path=tmp_path/'app.db')
    with connection(settings) as db:
        db.executescript('CREATE TABLE users(id TEXT PRIMARY KEY); PRAGMA user_version=1;')
        db.execute('INSERT INTO users VALUES(?)',('a'*32,))
    upgrade_phase3(settings)
    sid=str(uuid4())
    with connection(settings) as db:
        db.execute('INSERT INTO conversation_links VALUES(?,?,?,?,1,1)',(sid,'a'*32,AGENT_ID,'pending'))
    upgrade_phase3r(settings); upgrade_phase3r(settings)
    with connection(settings) as db:
        assert db.execute('SELECT session_id,state FROM conversation_links_v2_archive').fetchall()[0]['state']=='pending'
        assert db.execute('SELECT state FROM conversation_links').fetchone()[0]=='uncertain'
        row=db.execute('SELECT * FROM creation_operations').fetchone()
        assert row['manual_review']==1 and row['sent']==1 and row['last_error']=='legacy_pending'


def test_only_safe_launcher_and_occupied_ports_are_rejected(monkeypatch,tmp_path):
    from scripts import start_finanzas
    monkeypatch.delenv('FINANZAS_SAFE_LAUNCH',raising=False)
    with pytest.raises(UnsafeStartup): require_safe_launcher()
    for name in ['JWT_VERIFICATION_KEY','JWT_JWKS_FILE','OS_SECURITY_KEY','AGENTOS_INTERNAL_URL','APP_ORIGIN']:
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setattr(start_finanzas,'port_free',lambda port:False)
    with pytest.raises(UnsafeStartup,match='occupied'): start_finanzas.environment(tmp_path)
    monkeypatch.setenv('AGENTOS_INTERNAL_URL','http://127.0.0.1:7778')
    with pytest.raises(UnsafeStartup,match='alternative'): start_finanzas.environment(tmp_path)


def test_guard_rejects_old_server_before_any_database_initialization(monkeypatch):
    from apps.backend import auth,startup
    monkeypatch.setenv('FINANZAS_SAFE_LAUNCH','1')
    async def unsafe(): raise UnsafeStartup('old server')
    monkeypatch.setattr(startup,'verify_private_startup',unsafe)
    monkeypatch.setattr(auth,'initialize',lambda settings:pytest.fail('Must fail before touching persistence'))
    with pytest.raises(UnsafeStartup):
        with TestClient(auth.create_app()): pass


def test_real_agno_startup_policy_probe_passes_and_old_contract_fails(environment):
    e=environment
    asyncio.run(verify_private_startup(e['app'].state.agentos))
    async def old(request): return httpx.Response(404,json={'detail':'old'})
    adapter=AgentOSClient(e['cfg'],transport=httpx.MockTransport(old))
    with pytest.raises(UnsafeStartup): asyncio.run(verify_private_startup(adapter))
    asyncio.run(adapter.close())


def test_local_reservation_failure_rolls_back_before_remote(environment,monkeypatch):
    from contextlib import contextmanager
    e=environment; fault=install_fault(e,'healthy'); original=CreationService.__init__
    def fail_init(self,*args,**kwargs):
        original(self,*args,**kwargs)
        real_connection=self.connection
        class FailInsert:
            def __init__(self,db): self.db=db
            def execute(self,sql,*args):
                if sql.startswith('INSERT INTO creation_operations'):
                    raise sqlite3.OperationalError('simulated reservation transaction failure')
                return self.db.execute(sql,*args)
        @contextmanager
        def broken(settings):
            with real_connection(settings) as db: yield FailInsert(db)
        self.connection=broken
    monkeypatch.setattr(CreationService,'__init__',fail_init)
    key=str(uuid4())
    with pytest.raises(sqlite3.OperationalError): post_key(e['alice'],key)
    assert fault.calls==0
    with connection(e['settings']) as db:
        assert db.execute('SELECT count(*) FROM conversation_links').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM creation_operations').fetchone()[0]==0
    monkeypatch.setattr(CreationService,'__init__',original)
    assert post_key(e['alice'],key).status_code==201
    assert len(fault.submitted)==1


def test_stale_pending_after_worker_crash_is_recovered_by_get_only(environment,monkeypatch):
    e=environment; fault=install_fault(e,'healthy'); key=str(uuid4()); original=CreationService.transition
    def activation_crash(self,row,state,**kwargs):
        if state=='active': raise sqlite3.OperationalError('simulated worker crash before activation')
        return original(self,row,state,**kwargs)
    monkeypatch.setattr(CreationService,'transition',activation_crash)
    with pytest.raises(sqlite3.OperationalError): post_key(e['alice'],key)
    with connection(e['settings']) as db:
        assert db.execute('SELECT state,sent FROM creation_operations').fetchone()['state']=='pending'
        db.execute('UPDATE creation_operations SET next_check=0')
    monkeypatch.setattr(CreationService,'transition',original)
    asyncio.run(CreationService(e['settings'],connection,fault).reconcile_due())
    assert e['alice'].get(f'/api/agents/finanzas-ai/creation-operations/{key}').json()['state']=='active'
    assert fault.calls==1 and len(fault.submitted)==1


def test_concurrent_deletions_are_both_successful_without_remote_delete(environment):
    e=environment; result=create(e['alice']); sid=result.json()['session_id']; hdr=headers(e['alice'])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:e['alice'].request('DELETE',BASE+'/'+sid,headers=hdr,json={}).status_code,range(2)))
    assert results==[204,204]
    assert e['db'].get_session(sid) is not None
    assert e['alice'].get(BASE+'/'+sid).status_code==404


def test_backup_never_opens_original_sqlite_and_preserves_wal_shm(tmp_path,monkeypatch):
    import hashlib
    from scripts import backup_phase2
    monkeypatch.setattr(backup_phase2,'ROOT',tmp_path)
    (tmp_path/'agentos.py').write_text('# protected financial source')
    db=sqlite3.connect(tmp_path/'sesiones.db')
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE agno_sessions(session_id TEXT,user_id TEXT,content TEXT)')
    db.executemany('INSERT INTO agno_sessions VALUES(?,NULL,?)',[(str(i),'history-'+str(i)) for i in range(7)])
    db.commit()
    protected=[tmp_path/'agentos.py',*tmp_path.glob('sesiones.db*')]
    before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    original=sqlite3.connect
    def checked(database,*args,**kwargs):
        assert not str(database).startswith((tmp_path/'sesiones.db').as_uri())
        assert str(database) != str(tmp_path/'sesiones.db')
        return original(database,*args,**kwargs)
    monkeypatch.setattr(sqlite3,'connect',checked)
    try:
        destination=backup_phase2.backup()
        assert all(hashlib.sha256(p.read_bytes()).hexdigest()==h for p,h in before.items())
        with original((destination/'consistent/sesiones.db').as_uri()+'?mode=ro&immutable=1',uri=True) as copied:
            assert copied.execute('SELECT COUNT(*) FROM agno_sessions WHERE user_id IS NULL').fetchone()[0]==7
            assert copied.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    finally:
        db.close()


def test_delete_fences_timed_out_remote_and_rejects_late_rename(environment):
    from apps.backend.operation_lock import operation_lock
    e=environment; result=create(e['alice']); sid=result.json()['session_id']; hdr=headers(e['alice'])
    async def scenario():
        async with operation_lock(e['settings'],'remote-session:'+sid):
            # Represents an Agno operation still running after its caller timed out.
            delete=asyncio.create_task(asyncio.to_thread(e['alice'].request,'DELETE',BASE+'/'+sid,headers=hdr,json={}))
            await asyncio.sleep(0.1)
            assert not delete.done()
            with connection(e['settings']) as db:
                assert db.execute('SELECT state FROM conversation_links WHERE session_id=?',(sid,)).fetchone()[0]=='active'
        assert (await delete).status_code==204
    asyncio.run(scenario())
    auth={'Authorization':'Bearer '+token_for(e['cfg'].signing_key,e['owners'][0])}
    response=e['direct'].post('/sessions/'+sid+'/rename?type=agent',headers=auth,json={'session_name':'Late queued rename'})
    assert response.status_code==404
    assert e['db'].get_session(sid).session_data['session_name']=='Private conversation'
