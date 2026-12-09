"""Durable message outbox and sanitized event journal. Never retries a submitted message."""
import asyncio
from contextlib import suppress
import hashlib
import json
import logging
import time
from uuid import uuid4
from fastapi import HTTPException
from .agentos_client import AGENT_ID,AgentOSMissing,AgentOSUnavailable
from .run_client import native_events,run_result,cancel_remote,RunRemoteError
from .run_journal import Journal
from .operation_lock import operation_lock,OperationBusy

BUSY=('pending','active','uncertain','cancelling','unrecoverable','paused')
TERMINAL=('completed','failed','cancelled')
MAX_CONTENT=65536

class NativeGap(RunRemoteError): pass

class RunService(Journal):
    def __init__(self,settings,connection,remote,*,clock=time.time):
        self.settings,self.connection,self.remote,self.clock=settings,connection,remote,clock
        self.tasks={}; self.readers={}
    def row(self,rid):
        with self.connection(self.settings) as db: return db.execute('SELECT * FROM message_runs WHERE run_id=?',(rid,)).fetchone()
    def owned(self,owner,sid,rid=None):
        with self.connection(self.settings) as db:
            link=db.execute("SELECT * FROM conversation_links WHERE session_id=? AND owner_id=? AND agent_id=? AND state='active'",(sid,owner,AGENT_ID)).fetchone()
            row=db.execute('SELECT * FROM message_runs WHERE run_id=? AND owner_id=? AND session_id=? AND agent_id=?',(rid,owner,sid,AGENT_ID)).fetchone() if rid else None
        if not link or (rid and not row): raise HTTPException(404,'Conversation or run not found')
        return row
    def state(self,rid,state,*,error=None,content=None,verified=False):
        if state in TERMINAL:
            return self.finish(rid,state,error=error,content=content,verified=verified)
        with self.connection(self.settings) as db:
            db.execute("UPDATE message_runs SET state=?,error=?,updated_at=?,content=COALESCE(?,content),verified=? WHERE run_id=? AND state NOT IN ('completed','failed','cancelled')",(state,error,int(self.clock()),content,int(verified),rid))
    def append(self,rid,kind,data,*,native_index=None,content=None):
        with self.connection(self.settings) as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM message_runs WHERE run_id=?',(rid,)).fetchone()
            if row['state'] in TERMINAL: return False
            if native_index is not None:
                if native_index<=row['native_index']: return False
                if native_index!=row['native_index']+1: raise NativeGap()
            self._insert(db,rid,kind,data,native_index=native_index)
            if native_index is not None: db.execute('UPDATE message_runs SET native_index=? WHERE run_id=?',(native_index,rid))
            if content is not None: db.execute('UPDATE message_runs SET content=? WHERE run_id=?',(content,rid))
        return True
    async def submit(self,owner,sid,key,message):
        self.owned(owner,sid)
        hashed=hashlib.sha256(key.encode()).hexdigest()
        signature=hashlib.sha256(json.dumps([sid,message],ensure_ascii=False).encode()).hexdigest()
        async with operation_lock(self.settings,'session:'+sid):
            self.owned(owner,sid)
            with self.connection(self.settings) as db:
                db.execute('BEGIN IMMEDIATE')
                old=db.execute('SELECT * FROM message_runs WHERE owner_id=? AND key_hash=?',(owner,hashed)).fetchone()
                if old:
                    if old['request_hash']!=signature: raise HTTPException(409,'Idempotency key belongs to another message')
                    rid=old['run_id']; replay=True
                else:
                    self.storage_admission(db)
                    marks=','.join('?'*len(BUSY))
                    if db.execute(f'SELECT 1 FROM message_runs WHERE session_id=? AND state IN ({marks})',(sid,*BUSY)).fetchone(): raise HTTPException(409,'Conversation has an unresolved run')
                    mine=db.execute(f'SELECT COUNT(*) FROM message_runs WHERE owner_id=? AND state IN ({marks})',(owner,*BUSY)).fetchone()[0]
                    total=db.execute(f'SELECT COUNT(*) FROM message_runs WHERE state IN ({marks})',BUSY).fetchone()[0]
                    if mine>=2 or total>=8: raise HTTPException(429,'Run concurrency limit',headers={'Retry-After':'5'})
                    now=int(self.clock()); rate=hashlib.sha256(('messages:'+owner+':'+str(now//60)).encode()).hexdigest()
                    hits=db.execute('SELECT hits FROM rate_limits WHERE key=?',(rate,)).fetchone()
                    if hits and hits[0]>=10: raise HTTPException(429,'Message rate limit',headers={'Retry-After':'60'})
                    db.execute('INSERT INTO rate_limits VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET hits=hits+1',(rate,now+60))
                    rid=str(uuid4()); replay=False
                    db.execute("INSERT INTO message_runs(run_id,owner_id,agent_id,session_id,key_hash,request_hash,message,state,created_at,updated_at) VALUES(?,?,?,?,?,?,?,'pending',?,?)",(rid,owner,AGENT_ID,sid,hashed,signature,message,self.clock(),self.clock()))
            if not replay: self.append(rid,'status',{'state':'pending'})
        if self.row(rid)['state'] not in TERMINAL: self.launch(rid)
        return self.public(self.row(rid)),replay
    def public(self,row):
        return {k:row[k] for k in ['run_id','session_id','state','content','error']} | {'verified':bool(row['verified']),'events_complete':bool(row['events_complete']),'journal_expired':bool(row['journal_expired'])}
    def launch(self,rid):
        if rid not in self.tasks or self.tasks[rid].done():
            task=asyncio.create_task(self.produce(rid))
            self.tasks[rid]=task
            def finished(done):
                if self.tasks.get(rid) is done: self.tasks.pop(rid,None)
            task.add_done_callback(finished)
    async def reconcile(self,row):
        result=await run_result(self.remote(),row['owner_id'],row['session_id'],row['run_id'])
        state={'COMPLETED':'completed','ERROR':'failed','CANCELLED':'cancelled','PAUSED':'paused'}.get(result.get('status'))
        if not state: return False
        text=result.get('content') or ''
        if not isinstance(text,str) or len(text.encode())>MAX_CONTENT: raise RunRemoteError()
        # Sessions API must confirm the visible final answer before declaring completion.
        if state=='completed':
            session=await self.remote().get(row['session_id'],row['owner_id'])
            answers=[m['content'] for m in session['messages'] if m['role']=='assistant']
            if not answers or (text not in answers if row['state'] in TERMINAL else answers[-1]!=text): raise RunRemoteError()
        if state in TERMINAL:
            # The final answer can be verified even if intermediate native events
            # expired remotely. events_complete remains false and is public.
            self.finish(row['run_id'],state,error='run_failed' if state=='failed' else None,
                        content=text if state=='completed' else None,verified=True)
        else:
            self.state(row['run_id'],state,verified=True)
            self.append(row['run_id'],'snapshot',{'content':self.row(row['run_id'])['content'],'state':state})
            self.append(row['run_id'],'status',{'state':state})
        return True
    def consume(self,row,name,data):
        if name in ('replay','catch_up','subscribed'):
            if data.get('run_id')!=row['run_id'] or data.get('event')!=name: raise RunRemoteError()
            return
        if (data.get('run_id')!=row['run_id'] or data.get('session_id')!=row['session_id'] or data.get('agent_id')!=AGENT_ID): raise RunRemoteError()
        index=data.get('event_index')
        if type(index) is not int or index<0: raise RunRemoteError()
        if name!=data.get('event'): raise RunRemoteError()
        kind,public=self.project(name,data)
        payload=json.dumps(public,ensure_ascii=False,separators=(',',':'))
        if len(payload.encode())>MAX_CONTENT+128: raise RunRemoteError()
        overflow=False
        with self.connection(self.settings) as db:
            db.execute('BEGIN IMMEDIATE')
            current=db.execute('SELECT * FROM message_runs WHERE run_id=?',(row['run_id'],)).fetchone()
            if current['state'] in TERMINAL: return
            if index<=current['native_index']: return  # committed duplicate, not an out-of-order future event
            old=db.execute('SELECT kind,payload FROM run_reorder WHERE run_id=? AND native_index=?',(row['run_id'],index)).fetchone()
            if old and (old['kind']!=kind or old['payload']!=payload): raise RunRemoteError()
            count,size=db.execute('SELECT COUNT(*),COALESCE(SUM(length(CAST(payload AS BLOB))),0) FROM run_reorder WHERE run_id=?',(row['run_id'],)).fetchone()
            direct=index==current['native_index']+1 and not old
            if not old and not direct:
                if count>=self.settings.reorder_events or size+len(payload.encode())>self.settings.reorder_bytes:
                    overflow=True
                else: db.execute('INSERT INTO run_reorder VALUES(?,?,?,?)',(row['run_id'],index,kind,payload))
            cursor=current['native_index'];content=current['content']
            first={'kind':kind,'payload':payload} if direct else None
            while not overflow:
                item=first or db.execute('SELECT * FROM run_reorder WHERE run_id=? AND native_index=?',(row['run_id'],cursor+1)).fetchone()
                first=None
                if not item: break
                value=json.loads(item['payload'])
                if item['kind']=='content':
                    content+=value['delta']
                    if len(content.encode())>MAX_CONTENT: raise RunRemoteError()
                self._insert(db,row['run_id'],item['kind'],value,native_index=cursor+1)
                cursor+=1
                if item['kind']=='status' and value.get('state')=='reconciling':
                    db.execute('UPDATE message_runs SET native_terminal_index=? WHERE run_id=?',(cursor,row['run_id']))
                db.execute('DELETE FROM run_reorder WHERE run_id=? AND native_index=?',(row['run_id'],cursor))
            pending=db.execute('SELECT COUNT(*) FROM run_reorder WHERE run_id=?',(row['run_id'],)).fetchone()[0]
            gap=bool(pending or overflow)
            db.execute('UPDATE message_runs SET native_index=?,content=?,events_complete=?,gap_since=CASE WHEN ? THEN COALESCE(gap_since,?) ELSE NULL END WHERE run_id=?',
                       (cursor,content,int(not gap),gap,self.clock(),row['run_id']))
        if overflow: raise NativeGap()

    def project(self,name,data):
        kind='status'; public={'state':'active','activity':'processing'}
        if name=='RunContent':
            value=data.get('content')
            if value is not None:
                if not isinstance(value,str): raise RunRemoteError()
                if len(value.encode())>MAX_CONTENT: raise RunRemoteError()
                kind='content'; public={'delta':value}
        elif name in ('ToolCallStarted','ToolCallCompleted','ToolCallError'):
            tool=data.get('tool') or {}
            toolname=tool.get('tool_name','') if isinstance(tool,dict) else ''
            activity='knowledge' if any(s in toolname.lower() for s in ['knowledge','document']) else 'calculation' if toolname in {'add','subtract','multiply','divide','exponentiate','factorial','is_prime','square_root'} or 'calculate' in toolname.lower() else 'search' if any(s in toolname.lower() for s in ['search','duck','website']) else 'tool'
            kind='tool';public={'activity':activity,'state':'failed' if name=='ToolCallError' or (isinstance(tool,dict) and tool.get('tool_call_error')) else 'started' if name=='ToolCallStarted' else 'completed'}
        elif name in ('RunCompleted','RunError','RunCancelled','RunPaused'):
            public={'state':'reconciling'}
        elif name in ('RunStarted','RunContinued'): public={'state':'active','activity':'processing'}
        # Unknown events are acknowledged generically; no raw name, args, results, traces or reasoning.
        return kind,public
    async def produce(self,rid):
        try:
            async with operation_lock(self.settings,'run:'+rid,timeout=0):
                row=self.row(rid)
                if row['state'] in TERMINAL:
                    await self.repair(row)
                    return
                if row['state']=='paused': return
                self.owned(row['owner_id'],row['session_id'],rid)
                first=not row['sent']
                remaining=self.settings.run_seconds-(self.clock()-row['created_at'])
                if remaining<=0:
                    if first:
                        self.state(rid,'failed',error='expired_before_send',verified=True)
                    else:
                        with self.connection(self.settings) as db: db.execute('UPDATE message_runs SET cancel_requested=1 WHERE run_id=?',(rid,))
                        with suppress(AgentOSUnavailable): await cancel_remote(self.remote(),row['owner_id'],row['session_id'],rid)
                        try:
                            if await self.reconcile(row): return
                        except (AgentOSMissing,AgentOSUnavailable): pass
                        self.state(rid,'unrecoverable',error='duration_exceeded')
                    self.append(rid,'error',{'code':'duration_exceeded','message':'Se alcanzó el tiempo máximo de ejecución.'})
                    return
                if first and row['cancel_requested']:
                    self.state(rid,'cancelled',verified=True)
                    return
                if not first and row['gap_since'] is None:
                    try:
                        if await self.reconcile(row): return
                    except (AgentOSMissing,AgentOSUnavailable): pass
                if first:
                    try: await self.remote().get(row['session_id'],row['owner_id'])
                    except (AgentOSMissing,AgentOSUnavailable):
                        self.state(rid,'failed',error='service_unavailable',verified=True)
                        self.append(rid,'error',{'code':'service_unavailable','message':'No se pudo iniciar la ejecución.'})
                        return
                with self.connection(self.settings) as db:
                    changed=db.execute("UPDATE message_runs SET sent=1,state=CASE WHEN cancel_requested=1 THEN 'cancelling' ELSE 'active' END,updated_at=? WHERE run_id=? AND state NOT IN ('completed','failed','cancelled')",(int(self.clock()),rid)).rowcount
                if not changed: return
                if row['gap_since'] is not None:
                    with self.connection(self.settings) as db: db.execute('UPDATE message_runs SET gap_since=? WHERE run_id=?',(self.clock(),rid))
                try:
                    if row['cancel_requested']:
                        with suppress(AgentOSUnavailable): await cancel_remote(self.remote(),row['owner_id'],row['session_id'],rid)
                    async with asyncio.timeout(remaining):
                        source=native_events(self.remote(),row['owner_id'],row['session_id'],rid,
                            message=row['message'] if first else None,last_event_index=row['native_index'])
                        try:
                            while True:
                                current=self.row(rid)
                                wait=None if current['gap_since'] is None else max(.001,self.settings.gap_seconds-(self.clock()-current['gap_since']))
                                try:
                                    async with asyncio.timeout(wait): name,data=await anext(source)
                                except StopAsyncIteration: break
                                except TimeoutError:
                                    if current['gap_since'] is not None: raise NativeGap() from None
                                    raise
                                self.consume(row,name,data)
                                if self.row(rid)['cancel_requested']:
                                    with suppress(AgentOSUnavailable): await cancel_remote(self.remote(),row['owner_id'],row['session_id'],rid)
                        finally: await source.aclose()
                    if self.row(rid)['gap_since'] is not None: raise NativeGap()
                    if not await self.reconcile(self.row(rid)): raise RunRemoteError()
                except (AgentOSUnavailable,AgentOSMissing,ValueError,TimeoutError) as failure:
                    if self.row(rid)['state'] in TERMINAL: return
                    if isinstance(failure,TimeoutError):
                        with self.connection(self.settings) as db: db.execute('UPDATE message_runs SET cancel_requested=1 WHERE run_id=?',(rid,))
                        with suppress(AgentOSUnavailable): await cancel_remote(self.remote(),row['owner_id'],row['session_id'],rid)
                    current=self.row(rid)
                    if current['gap_since'] is None or current['recoveries']>=2:
                        try:
                            if await self.reconcile(current): return
                        except (AgentOSMissing,AgentOSUnavailable): pass
                    current=self.row(rid)
                    tries=current['recoveries']+1
                    code='native_event_gap' if isinstance(failure,NativeGap) or current['gap_since'] is not None else 'upstream_busy' if isinstance(failure,RunRemoteError) and failure.status==429 else 'recovery_required'
                    self.state(rid,'unrecoverable' if tries>=3 else 'uncertain',error=code)
                    with self.connection(self.settings) as db: db.execute('UPDATE message_runs SET recoveries=? WHERE run_id=?',(tries,rid))
                    self.append(rid,'error',{'code':code,'message':'El servicio está ocupado.' if code=='upstream_busy' else 'Se perdió la conexión. La ejecución no se reenviará.'})
        except OperationBusy: return
        except asyncio.CancelledError:
            if self.row(rid)['state'] not in TERMINAL: self.state(rid,'uncertain',error='backend_interrupted')
            raise
        except Exception:
            if self.row(rid)['state'] not in TERMINAL:
                self.state(rid,'unrecoverable',error='run_unavailable')
                with suppress(AgentOSUnavailable): self.append(rid,'error',{'code':'run_unavailable','message':'No se pudo recuperar la ejecución.'})
    async def cancel(self,owner,sid,rid):
        row=self.owned(owner,sid,rid)
        if row['state'] in TERMINAL: return self.public(row)
        with self.connection(self.settings) as db:
            db.execute('BEGIN IMMEDIATE')
            local=db.execute("UPDATE message_runs SET cancel_requested=1,state='cancelled',verified=1 WHERE run_id=? AND remote_claimed=0 AND state NOT IN ('completed','failed','cancelled')",(rid,)).rowcount
            if local:
                self._finish(db,rid,'cancelled',verified=True)
            if not local:
                db.execute("UPDATE message_runs SET cancel_requested=1,state='cancelling' WHERE run_id=? AND state NOT IN ('completed','failed','cancelled')",(rid,))
        if local:
            return self.public(self.row(rid))
        with suppress(AgentOSUnavailable): await cancel_remote(self.remote(),owner,sid,rid)
        current=self.row(rid)
        if current['state'] not in TERMINAL: self.append(rid,'status',{'state':current['state']})
        return self.public(current)
    async def recover_startup(self):
        with self.connection(self.settings) as db:
            db.execute("UPDATE message_runs SET state='uncertain' WHERE state IN ('active','cancelling')")
            terminals=db.execute("SELECT * FROM message_runs WHERE state IN ('completed','failed','cancelled') AND journal_expired=0 AND terminal_ready=0 LIMIT 100").fetchall()
        for row in terminals:
            self.launch(row['run_id'])
    async def worker(self):
        last_cleanup=0
        while True:
            try:
                if self.settings.journal_cleanup_enabled and self.clock()-last_cleanup>=60:
                    self.cleanup();last_cleanup=self.clock()
                with self.connection(self.settings) as db:
                    terminals=db.execute("SELECT run_id FROM message_runs WHERE state IN ('completed','failed','cancelled') AND journal_expired=0 AND terminal_ready=0 LIMIT 8").fetchall()
                    rows=db.execute("SELECT run_id FROM message_runs WHERE state IN ('pending','active','uncertain','cancelling') AND updated_at<=? LIMIT 8",(int(self.clock())-5,)).fetchall()
                for row in [*terminals,*rows]: self.launch(row['run_id'])
            except asyncio.CancelledError: raise
            except Exception: logging.getLogger(__name__).warning('Run recovery cycle unavailable')
            await asyncio.sleep(2)
    async def close(self):
        tasks=list(self.tasks.values())
        for task in tasks: task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError): await task
