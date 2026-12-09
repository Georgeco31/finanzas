"""Phase 4R regression tests: isolated SQLite/real Agno fixtures, no Gemini calls."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import time
import tracemalloc
from uuid import uuid4
import pytest
from apps.backend.tests.test_runs import runenv,send,settled,path,frames
from apps.backend.tests.test_conversations import headers,BASE
from apps.backend.auth import connection,Settings,upgrade_phase4r
from apps.backend.run_service import RunService,NativeGap
from apps.backend.run_client import RunRemoteError


def reserve(e):
    service=e['app'].state.runs;service.launch=lambda _:None
    rid=send(e).json()['run_id']
    return service,rid


def event(service,rid,index,text=None,name='RunContent'):
    row=service.row(rid)
    return {'event':name,'event_index':index,'run_id':rid,'session_id':row['session_id'],'agent_id':'finanzas-ai',**({'content':text} if text is not None else {})}


def journal(service,rid):
    with connection(service.settings) as db:
        return [(r['seq'],json.loads(r['payload'])) for r in db.execute('SELECT * FROM run_events WHERE run_id=? ORDER BY seq',(rid,))]


@pytest.mark.parametrize('stage',['before_snapshot','after_snapshot','after_terminal'])
def test_terminal_transaction_rolls_back_every_interruption(runenv,stage):
    svc,rid=reserve(runenv);before=journal(svc,rid)
    def fault(point):
        if point==stage: raise RuntimeError('test process interruption')
    svc._terminal_checkpoint=fault
    with pytest.raises(RuntimeError):svc.finish(rid,'completed',content='answer',verified=True)
    assert svc.row(rid)['state']=='pending' and not svc.row(rid)['verified']
    assert journal(svc,rid)==before
    svc._terminal_checkpoint=lambda _:None
    svc.finish(rid,'completed',content='answer',verified=True)
    svc.finish(rid,'completed',content='answer',verified=True)
    assert [v['type'] for _,v in journal(svc,rid)]==['status','snapshot','completed']
    with pytest.raises(RunRemoteError):svc.finish(rid,'cancelled',verified=True)


@pytest.mark.parametrize('partial',['no_snapshot','snapshot_only'])
def test_legacy_terminal_repair_after_restart_and_sse_reconnect(runenv,partial):
    e=runenv;rid=send(e).json()['run_id'];assert settled(e,rid)['state']=='completed'
    svc=e['app'].state.runs
    with connection(e['settings']) as db:
        snapshot=db.execute("SELECT seq FROM run_events WHERE run_id=? AND json_extract(payload,'$.type')='snapshot'",(rid,)).fetchone()[0]
        db.execute('DELETE FROM run_events WHERE run_id=? AND seq>=?',(rid,snapshot if partial=='no_snapshot' else snapshot+1))
        maximum=db.execute('SELECT MAX(seq) FROM run_events WHERE run_id=?',(rid,)).fetchone()[0]
        db.execute('UPDATE message_runs SET last_seq=?,terminal_ready=0 WHERE run_id=?',(maximum,rid))
    fresh=RunService(e['settings'],connection,lambda:e['adapter'])
    async def restart():
        await fresh.recover_startup()
        for task in list(fresh.tasks.values()):await task
    e['client'].portal.call(restart)
    values=journal(fresh,rid)
    assert [x['type'] for _,x in values].count('snapshot')==1
    assert [x['type'] for _,x in values].count('completed')==1
    assert values[-1][1]['type']=='completed'
    assert [i for i,_ in values]==list(range(len(values)))
    c=e['user'](0);replay=frames(c.get(path(e,0,rid)+'/events',headers={'Last-Event-ID':str(maximum)}).text)
    assert replay[-1]['type']=='completed'
    assert fresh.row(rid)['verified'] and fresh.row(rid)['content']=='Hola 🌎'


def test_two_os_processes_finalize_exactly_once(runenv):
    svc,rid=reserve(runenv)
    code="""import sys
from pathlib import Path
from apps.backend.auth import Settings,connection
from apps.backend.run_service import RunService
s=RunService(Settings(db_path=Path(sys.argv[1])),connection,lambda:None)
s.finish(sys.argv[2],'completed',content='same answer',verified=True)
"""
    procs=[subprocess.Popen([__import__('sys').executable,'-B','-c',code,str(svc.settings.db_path),rid],env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'}) for _ in range(2)]
    assert [p.wait(10) for p in procs]==[0,0]
    values=journal(svc,rid)
    assert [v['type'] for _,v in values]==['status','snapshot','completed']
    assert [i for i,_ in values]==[0,1,2]


@pytest.mark.parametrize('indices',[(0,1,2),(0,2,1),(0,1,1,2),(0,1,2,0,1,2)])
def test_native_order_duplicate_and_replay_integrity(runenv,indices):
    svc,rid=reserve(runenv)
    for i in indices:svc.consume(svc.row(rid),'RunContent',event(svc,rid,i,str(i)))
    row=svc.row(rid)
    assert row['native_index']==2 and row['content']=='012'
    assert row['events_complete'] and row['gap_since'] is None
    assert [v['delta'] for _,v in journal(svc,rid) if v['type']=='content']==list('012')


def test_gap_buffer_survives_collector_restart(runenv):
    svc,rid=reserve(runenv)
    for i in [0,2]:svc.consume(svc.row(rid),'RunContent',event(svc,rid,i,str(i)))
    assert svc.row(rid)['content']=='0' and svc.row(rid)['native_index']==0
    assert not svc.row(rid)['events_complete']
    fresh=RunService(svc.settings,connection,lambda:None)
    fresh.consume(fresh.row(rid),'RunContent',event(fresh,rid,1,'1'))
    assert fresh.row(rid)['content']=='012' and fresh.row(rid)['events_complete']


def test_reorder_buffer_is_bounded_and_sanitized(runenv):
    svc,rid=reserve(runenv);svc.settings=replace(svc.settings,reorder_events=2)
    for i in [2,3]:
        data=event(svc,rid,i,name='ToolCallStarted');data['tool']={'tool_name':'search','tool_args':{'private':'SECRET'}}
        svc.consume(svc.row(rid),'ToolCallStarted',data)
    with pytest.raises(NativeGap):svc.consume(svc.row(rid),'RunContent',event(svc,rid,4,'valid'))
    with connection(svc.settings) as db:
        rows=db.execute('SELECT payload FROM run_reorder').fetchall()
    assert len(rows)==2 and 'SECRET' not in str([r[0] for r in rows])
    assert svc.row(rid)['native_index']==-1 and not svc.row(rid)['events_complete']


@pytest.mark.parametrize('recoverable',[True,False])
def test_gap_resume_or_explicit_unrecoverable(runenv,monkeypatch,recoverable):
    import apps.backend.run_service as module
    e=runenv;svc,rid=reserve(e);cursors=[]
    async def source(*args,message=None,last_event_index=-1,**kwargs):
        cursors.append((message,last_event_index))
        for i in ([0,2] if len(cursors)==1 or not recoverable else [1,2]):
            yield 'RunContent',event(svc,rid,i,str(i))
    async def no_result(*args):raise RunRemoteError()
    monkeypatch.setattr(module,'native_events',source);monkeypatch.setattr(module,'run_result',no_result)
    # Avoid a complete final result; test recovery of intermediate events itself.
    for _ in range(3):e['client'].portal.call(svc.produce,rid)
    row=svc.row(rid)
    assert [x[1] for x in cursors]==[-1,0,2 if recoverable else 0]
    assert cursors[0][0] is not None and all(x[0] is None for x in cursors[1:])
    if recoverable:assert row['content']=='012' and row['events_complete']
    else:assert row['state']=='unrecoverable' and row['error']=='native_event_gap' and not row['verified']


def test_gap_timeout_and_terminal_ahead_of_missing_event(runenv,monkeypatch):
    import apps.backend.run_service as module
    svc,rid=reserve(runenv);svc.settings=replace(svc.settings,gap_seconds=.05)
    async def source(*args,**kw):
        yield 'RunContent',event(svc,rid,0,'A')
        yield 'RunCompleted',event(svc,rid,2,name='RunCompleted')
        await asyncio.sleep(10)
    async def absent(*args):raise RunRemoteError()
    monkeypatch.setattr(module,'native_events',source);monkeypatch.setattr(module,'run_result',absent)
    began=time.monotonic();runenv['client'].portal.call(svc.produce,rid)
    assert time.monotonic()-began<1
    assert svc.row(rid)['state']=='uncertain' and svc.row(rid)['error']=='native_event_gap'
    assert not any(x['type']=='completed' for _,x in journal(svc,rid))


def test_expired_native_events_can_verify_only_authoritative_final_content(runenv,monkeypatch):
    import apps.backend.run_service as module
    svc,rid=reserve(runenv)
    svc.consume(svc.row(rid),'RunContent',event(svc,rid,0,'partial'))
    svc.consume(svc.row(rid),'RunCompleted',event(svc,rid,2,name='RunCompleted'))
    async def result(*args):return {'status':'COMPLETED','content':'FINAL'}
    async def session(*args):return {'messages':[{'role':'assistant','content':'WRONG'}]}
    monkeypatch.setattr(module,'run_result',result);monkeypatch.setattr(runenv['adapter'],'get',session)
    with pytest.raises(RunRemoteError):runenv['client'].portal.call(svc.reconcile,svc.row(rid))
    assert svc.row(rid)['state']=='pending'
    async def correct(*args):return {'messages':[{'role':'assistant','content':'FINAL'}]}
    monkeypatch.setattr(runenv['adapter'],'get',correct)
    runenv['client'].portal.call(svc.reconcile,svc.row(rid))
    row=svc.row(rid)
    assert row['state']=='completed' and row['verified'] and row['content']=='FINAL'
    assert not row['events_complete']
    assert journal(svc,rid)[-2][1]['events_complete'] is False


def age(svc,rid):
    with connection(svc.settings) as db:db.execute('UPDATE message_runs SET terminal_at=? WHERE run_id=?',(int(svc.clock())-svc.settings.journal_retention_seconds-1,rid))


def test_retention_explicit_expiry_final_result_and_idempotency(runenv):
    e=runenv;key=str(uuid4());rid=send(e,key=key).json()['run_id'];settled(e,rid);svc=e['app'].state.runs
    age(svc,rid);before=svc.row(rid)['content'];seq=svc.row(rid)['last_seq']
    assert svc.cleanup(dry_run=True)==[rid] and journal(svc,rid)
    assert svc.cleanup()==[rid] and svc.cleanup()==[]
    row=svc.row(rid);assert row['journal_expired'] and row['content']==before and row['last_seq']==seq
    c=e['user'](0);assert c.get(path(e,0,rid)+'/events').status_code==410
    assert c.get(path(e,0,rid)).json()['content']==before
    assert send(e,key=key).json()['run_id']==rid
    assert c.get(BASE+'/'+e['sids'][0]).status_code==200
    assert c.get(BASE+'/'+e['sids'][0]).json()['messages'][-1]['content']==before


@pytest.mark.parametrize('state',['pending','active','uncertain','unrecoverable','paused','cancelling'])
def test_retention_never_purges_unresolved_runs(runenv,state):
    svc,rid=reserve(runenv);svc.state(rid,state);age(svc,rid)
    assert svc.cleanup()==[] and journal(svc,rid)


def test_retention_lease_and_concurrent_cleanup(runenv):
    svc,rid=reserve(runenv);svc.finish(rid,'failed',verified=True);age(svc,rid)
    with connection(svc.settings) as db:db.execute('INSERT INTO run_readers VALUES(?,?,?)',('reader',rid,svc.clock()+130))
    with ThreadPoolExecutor(2) as pool:assert list(pool.map(lambda _:svc.cleanup(),range(2)))==[[],[]]
    assert journal(svc,rid)
    with connection(svc.settings) as db:db.execute('DELETE FROM run_readers')
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:svc.cleanup(),range(2)))
    assert sorted(map(len,results))==[0,1]


def test_storage_pressure_rejects_new_work_without_deleting_history(runenv):
    svc,rid=reserve(runenv);svc.finish(rid,'failed',verified=True)
    svc.settings=replace(svc.settings,journal_max_bytes=1)
    assert send(runenv).status_code==507
    assert journal(svc,rid) and svc.row(rid)['state']=='failed'


def test_bounded_synthetic_memory_and_storage(runenv,record_property):
    svc,rid=reserve(runenv);tracemalloc.start();start=tracemalloc.get_traced_memory()[0]
    for i in range(250):svc.consume(svc.row(rid),'RunContent',event(svc,rid,i,'x'*128))
    _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    with connection(svc.settings) as db:
        size=db.execute('SELECT SUM(length(CAST(payload AS BLOB))) FROM run_events').fetchone()[0]
        buffered=db.execute('SELECT COUNT(*) FROM run_reorder').fetchone()[0]
    record_property('peak_growth_bytes',peak-start);record_property('journal_payload_bytes',size)
    assert peak-start<8*1024*1024 and size<500_000 and buffered==0
    assert len(svc.row(rid)['content'])==32000


def test_noncooperative_producer_timeout_is_not_claimed_cancelled(runenv,monkeypatch):
    import apps.backend.run_service as module
    svc,rid=reserve(runenv);svc.settings=replace(svc.settings,run_seconds=.05)
    # Mark as remotely claimed: this is not a locally cancellable reservation.
    with connection(svc.settings) as db:db.execute('UPDATE message_runs SET remote_claimed=1,created_at=? WHERE run_id=?',(time.time(),rid))
    remote_alive=[True];cancel_calls=[]
    async def blocked(*args,**kw):
        await asyncio.sleep(20)
        yield 'unused',{}
    async def absent(*args):raise RunRemoteError()
    async def accepted(*args):cancel_calls.append(True) # acknowledgement does not stop remote work
    monkeypatch.setattr(module,'native_events',blocked);monkeypatch.setattr(module,'run_result',absent);monkeypatch.setattr(module,'cancel_remote',accepted)
    runenv['client'].portal.call(svc.produce,rid)
    assert cancel_calls and remote_alive[0] and svc.row(rid)['state'] not in ('cancelled','completed')
    assert not svc.row(rid)['verified']


def test_additive_schema5_migration_is_explicit_and_idempotent(tmp_path):
    from apps.backend.auth import initialize
    cfg=Settings(db_path=tmp_path/'app.db');initialize(cfg)
    upgrade_phase4r(cfg)
    with connection(cfg) as db:assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and db.execute('PRAGMA user_version').fetchone()[0]==5

@pytest.mark.parametrize('stage',['before_snapshot','after_snapshot'])
def test_process_crash_rolls_back_then_fresh_backend_repairs(runenv,tmp_path,stage):
    svc,rid=reserve(runenv);marker=tmp_path/'checkpoint'
    code="""import sys,time
from pathlib import Path
from apps.backend.auth import Settings,connection
from apps.backend.run_service import RunService
s=RunService(Settings(db_path=Path(sys.argv[1])),connection,lambda:None)
def crashpoint(stage):
 if stage==sys.argv[3]:
  Path(sys.argv[4]).write_text('ready')
  time.sleep(30)
s._terminal_checkpoint=crashpoint
s.finish(sys.argv[2],'completed',content='answer',verified=True)
"""
    args=[__import__('sys').executable,'-B','-c',code,str(svc.settings.db_path),rid,stage,str(marker)]
    child=subprocess.Popen(args,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
    try:
        end=time.monotonic()+8
        while not marker.exists() and time.monotonic()<end:time.sleep(.02)
        assert marker.exists();child.kill();child.wait(5)
    finally:
        if child.poll() is None:child.kill();child.wait(5)
    assert svc.row(rid)['state']=='pending'
    assert [x['type'] for _,x in journal(svc,rid)]==['status']
    fresh=RunService(svc.settings,connection,lambda:None)
    fresh.finish(rid,'completed',content='answer',verified=True)
    assert [x['type'] for _,x in journal(fresh,rid)]==['status','snapshot','completed']


def test_full_reorder_buffer_accepts_the_missing_contiguous_event(runenv):
    svc,rid=reserve(runenv);svc.settings=replace(svc.settings,reorder_events=2)
    for i in [2,3,0,1]:svc.consume(svc.row(rid),'RunContent',event(svc,rid,i,str(i)))
    assert svc.row(rid)['content']=='0123' and svc.row(rid)['events_complete']


def test_verified_result_without_observed_native_terminal_does_not_claim_event_integrity(runenv):
    svc,rid=reserve(runenv)
    with connection(svc.settings) as db:db.execute('UPDATE message_runs SET remote_claimed=1 WHERE run_id=?',(rid,))
    svc.finish(rid,'completed',content='authoritative snapshot',verified=True)
    assert svc.row(rid)['verified'] and not svc.row(rid)['events_complete']


def test_missing_middle_public_frame_is_explicit_not_silently_skipped(runenv):
    e=runenv;rid=send(e).json()['run_id'];assert settled(e,rid)['state']=='completed'
    with connection(e['settings']) as db:db.execute('DELETE FROM run_events WHERE run_id=? AND seq=1',(rid,))
    response=e['user'](0).get(path(e,0,rid)+'/events')
    assert response.status_code==503
    assert e['user'](0).get(path(e,0,rid)).json()['content']=='Hola 🌎'


def test_database_capacity_threshold_rejects_admission(runenv):
    svc,rid=reserve(runenv);svc.finish(rid,'failed',verified=True)
    svc.settings=replace(svc.settings,database_max_bytes=1)
    assert send(runenv).status_code==507


def test_cleanup_respects_batch_limit_and_lease_expiration(runenv):
    svc,rid=reserve(runenv);svc.finish(rid,'failed',verified=True);age(svc,rid)
    with connection(svc.settings) as db:db.execute('INSERT INTO run_readers VALUES(?,?,?)',('dead-reader',rid,svc.clock()-1))
    assert svc.cleanup(limit=1)==[rid]
    with connection(svc.settings) as db:assert db.execute('SELECT COUNT(*) FROM run_readers').fetchone()[0]==0


def test_populated_schema4_upgrade_preserves_results_and_auth(runenv):
    from apps.backend.auth import initialize
    svc,rid=reserve(runenv);svc.finish(rid,'completed',content='preserved result',verified=True)
    with connection(svc.settings) as db:
        users=db.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        db.execute('DROP INDEX journal_retention');db.execute('DROP TABLE run_readers');db.execute('DROP TABLE run_reorder')
        for column in ['journal_expired','last_seq','native_terminal_index','terminal_at','terminal_ready','events_complete','gap_since']:
            db.execute('ALTER TABLE message_runs DROP COLUMN '+column)
        db.execute('PRAGMA user_version=4')
    with pytest.raises(RuntimeError,match='migrate_phase4r'):initialize(svc.settings)
    upgrade_phase4r(svc.settings);upgrade_phase4r(svc.settings)
    with connection(svc.settings) as db:
        assert db.execute('SELECT COUNT(*) FROM users').fetchone()[0]==users
        row=db.execute('SELECT * FROM message_runs WHERE run_id=?',(rid,)).fetchone()
        assert row['content']=='preserved result' and row['last_seq']==2 and row['terminal_at'] is not None
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
