"""Real TCP probes against temporary Agno/public servers, controlled models only."""
import asyncio
from dataclasses import replace
import json
import os
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
import httpx
import pytest
import uvicorn
from apps.backend.tests.test_runs import runenv,send,settled,path,SlowModel
from apps.backend.tests.test_run_contract import ControlledModel,CALLS
from apps.backend.auth import connection
from apps.backend.agentos_client import AgentOSClient,InternalSettings

pytestmark=pytest.mark.skipif(os.getenv('RUN_LOCAL_HTTP_TESTS')!='1',reason='Explicit isolated TCP tests')

@contextmanager
def server(app,**ssl):
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    instance=uvicorn.Server(uvicorn.Config(app,log_level='critical',access_log=False,lifespan='off',timeout_graceful_shutdown=1,**ssl))
    thread=threading.Thread(target=lambda:instance.run(sockets=[sock]),daemon=True);thread.start()
    try:
        end=time.monotonic()+5
        while not instance.started and time.monotonic()<end:time.sleep(.01)
        assert instance.started
        yield port
    finally:
        instance.should_exit=True;thread.join(4);sock.close();assert not thread.is_alive()


@pytest.mark.parametrize('runenv',[SlowModel],indirect=True)
def test_two_actual_tcp_readers_hold_cleanup_leases(runenv,tmp_path):
    e=runenv;svc=e['app'].state.runs
    cert=tmp_path/'cert.pem';key=tmp_path/'key.pem'
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',str(key),'-out',str(cert),'-days','1','-subj','/CN=localhost'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    old=e['app'].state.agentos
    with server(e['direct'].app) as native:
        adapter=AgentOSClient(InternalSettings(base_url=f'http://127.0.0.1:{native}',signing_key=e['cfg'].signing_key))
        e['app'].state.agentos=adapter
        try:
            gate=threading.Event()
            async def public_app(scope,receive,send_message):
                parked=False
                async def fenced(message):
                    nonlocal parked
                    await send_message(message)
                    if not parked and scope.get('path','').endswith('/events') and message.get('body',b'').startswith(b'id:'):
                        parked=True
                        while not gate.is_set():await asyncio.sleep(.01)
                await e['app'](scope,receive,fenced)
            with server(public_app,ssl_keyfile=str(key),ssl_certfile=str(cert)) as public:
                c=httpx.Client(base_url=f'https://localhost:{public}',verify=False,trust_env=False,cookies=dict(e['user'](0).cookies),timeout=8)
                rid=send(e).json()['run_id'];before=len(CALLS);release=threading.Event();ready=[threading.Event(),threading.Event()];ids=[[],[]]
                def reader(n):
                    with httpx.Client(base_url=f'https://localhost:{public}',verify=False,trust_env=False,cookies=dict(c.cookies),timeout=8) as browser:
                        with browser.stream('GET',path(e,0,rid)+'/events') as response:
                            assert response.status_code==200
                            for line in response.iter_lines():
                                if line.startswith('data: '):
                                    value=json.loads(line[6:]);ids[n].append(value['event_id']);ready[n].set()
                                    if release.is_set():break
                with __import__('concurrent.futures').futures.ThreadPoolExecutor(2) as pool:
                    workers=[pool.submit(reader,n) for n in range(2)]
                    assert all(r.wait(3) for r in ready)
                    with connection(e['settings']) as db:assert db.execute('SELECT COUNT(*) FROM run_readers WHERE run_id=?',(rid,)).fetchone()[0]==2
                    assert c.get(path(e,0,rid)+'/events').status_code==429
                    # Purge and readers overlap while the real run finishes. Active leases
                    # keep even an artificially aged terminal journal intact.
                    end=time.monotonic()+8
                    while time.monotonic()<end:
                        final=e['user'](0).get(path(e,0,rid)).json()
                        if final['state']=='completed':break
                        time.sleep(.03)
                    assert final['state']=='completed'
                    with connection(e['settings']) as db:db.execute('UPDATE message_runs SET terminal_at=? WHERE run_id=?',(time.time()-604801,rid))
                    svc.cleanup()
                    # Both live TCP streams are parked at the transport boundary.
                    with connection(e['settings']) as db:
                        readers=db.execute('SELECT COUNT(*) FROM run_readers WHERE run_id=?',(rid,)).fetchone()[0]
                        expired=db.execute('SELECT journal_expired FROM message_runs WHERE run_id=?',(rid,)).fetchone()[0]
                    assert readers==2 and not expired
                    gate.set();release.set()
                    for task in workers:task.result(4)
                assert all(values and values==sorted(set(values)) for values in ids)
                assert len(CALLS)==before or len(CALLS)==before+1
                end=time.monotonic()+2
                while svc.readers and time.monotonic()<end:time.sleep(.01)
                assert not svc.readers
                svc.cleanup();assert c.get(path(e,0,rid)+'/events').status_code==410
                c.close()
        finally:
            if 'gate' in locals():gate.set()
            e['client'].portal.call(svc.close);e['client'].portal.call(adapter.close);e['app'].state.agentos=old


STARTED=threading.Event();RETURNED=threading.Event()
class BlockedModel(ControlledModel):
    async def ainvoke_stream(self,*a,**kw):
        from agno.models.response import ModelResponse
        STARTED.set()
        def blocking_provider():
            time.sleep(1.0)
            RETURNED.set()
        await asyncio.to_thread(blocking_provider)  # thread survives cancellation of its asyncio waiter
        yield ModelResponse(role='assistant',content='late result')

@pytest.mark.parametrize('runenv',[BlockedModel],indirect=True)
def test_real_remote_producer_outlives_local_deadline(runenv):
    e=runenv;STARTED.clear();RETURNED.clear();svc=e['app'].state.runs
    svc.settings=replace(svc.settings,run_seconds=.2)
    old=e['app'].state.agentos
    with server(e['direct'].app) as port:
        adapter=AgentOSClient(InternalSettings(base_url=f'http://127.0.0.1:{port}',signing_key=e['cfg'].signing_key));e['app'].state.agentos=adapter
        try:
            rid=send(e).json()['run_id'];assert STARTED.wait(2)
            end=time.monotonic()+.8
            while time.monotonic()<end:
                row=svc.row(rid)
                if row['cancel_requested']:break
                time.sleep(.01)
            assert row['cancel_requested'] and not RETURNED.is_set()
            assert row['state'] not in ('completed','cancelled') and not row['verified']
            assert RETURNED.wait(2) # cancellation acknowledgement did not preempt the provider
        finally:
            e['client'].portal.call(svc.close);e['client'].portal.call(adapter.close);e['app'].state.agentos=old

@pytest.mark.parametrize('runenv',[SlowModel],indirect=True)
def test_real_agno_resume_recovers_a_missing_native_content_event(runenv,monkeypatch):
    import apps.backend.run_service as module
    e=runenv;svc=e['app'].state.runs;svc.settings=replace(svc.settings,gap_seconds=.15)
    original=module.native_events;dropped=[];cursors=[]
    async def lossy(*args,**kw):
        cursors.append(kw.get('last_event_index',-1))
        source=original(*args,**kw)
        try:
            async for name,data in source:
                if name=='RunContent' and not dropped:
                    dropped.append(data['event_index']);continue
                yield name,data
        finally:await source.aclose()
    monkeypatch.setattr(module,'native_events',lossy)
    old=e['app'].state.agentos;before=len(CALLS)
    with server(e['direct'].app) as port:
        adapter=AgentOSClient(InternalSettings(base_url=f'http://127.0.0.1:{port}',signing_key=e['cfg'].signing_key));e['app'].state.agentos=adapter
        try:
            rid=send(e).json()['run_id'];end=time.monotonic()+9
            while time.monotonic()<end:
                row=svc.row(rid)
                if row['state']=='uncertain':
                    assert row['native_index']<dropped[0];e['client'].portal.call(svc.produce,rid)
                if svc.row(rid)['state']=='completed':break
                time.sleep(.02)
            row=svc.row(rid)
            assert row['state']=='completed' and row['events_complete'] and row['verified']
            assert row['content']=='visible '*100 and len(CALLS)==before+1
            assert len(cursors)>=2 and cursors[1]<dropped[0]
        finally:
            e['client'].portal.call(svc.close);e['client'].portal.call(adapter.close);e['app'].state.agentos=old
