"""Public run API: JSON+CSRF for writes; authorized SSE replay for reads."""
import asyncio
import json
import re
from uuid import uuid4
from typing import Annotated
from fastapi import APIRouter,Depends,Header,HTTPException,Query,Request,Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel,ConfigDict,Field,field_validator
from .agentos_client import AGENT_ID,AgentOSUnavailable,AgentOSMissing
from .conversations import UUID4,EmptyInput
from .run_service import TERMINAL

class JournalResponse(StreamingResponse):
    """Always close the iterator, including ASGI send errors/client disconnects."""
    def __init__(self,*args,release,**kwargs):
        super().__init__(*args,**kwargs);self.release=release
    async def __call__(self,scope,receive,send):
        try: await super().__call__(scope,receive,send)
        finally:
            try: await self.body_iterator.aclose()
            finally: self.release()

class MessageInput(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    message:str=Field(min_length=1,max_length=3000)
    @field_validator('message')
    @classmethod
    def visible(cls,value):
        if not value.strip() or '\0' in value: raise ValueError('Invalid message')
        return value

def run_router(settings,connection,authenticated_user,session):
    routes=APIRouter(prefix='/api/agents/{agent_id}/conversations/{session_id}/runs')
    def valid(agent,sid,rid=None):
        if agent!=AGENT_ID or not re.fullmatch(UUID4,sid) or (rid and not re.fullmatch(UUID4,rid)):
            raise HTTPException(404,'Conversation or run not found')
    def query(request,allowed=()):
        if any(k not in allowed for k in request.query_params): raise HTTPException(422,'Invalid request')
    @routes.post('',status_code=202)
    async def submit(agent_id:str,session_id:str,body:MessageInput,request:Request,response:Response,
                     idempotency_key:Annotated[str,Header()],owner:str=Depends(authenticated_user)):
        valid(agent_id,session_id);query(request)
        if not re.fullmatch(UUID4,idempotency_key): raise HTTPException(422,'Invalid idempotency key')
        result,replay=await request.app.state.runs.submit(owner,session_id,idempotency_key,body.message)
        response.headers['Idempotency-Replayed']='true' if replay else 'false'
        return result
    @routes.get('/{run_id}')
    async def get(agent_id:str,session_id:str,run_id:str,request:Request,owner:str=Depends(authenticated_user)):
        valid(agent_id,session_id,run_id);query(request)
        return request.app.state.runs.public(request.app.state.runs.owned(owner,session_id,run_id))
    @routes.post('/{run_id}/recover',status_code=202)
    async def recover(agent_id:str,session_id:str,run_id:str,body:EmptyInput,request:Request,owner:str=Depends(authenticated_user)):
        valid(agent_id,session_id,run_id);query(request)
        service=request.app.state.runs
        row=service.owned(owner,session_id,run_id)
        if row['state'] not in TERMINAL or service.terminal_needs_repair(row): service.launch(run_id)
        return service.public(row)
    @routes.post('/{run_id}/cancel',status_code=202)
    async def cancel(agent_id:str,session_id:str,run_id:str,body:EmptyInput,request:Request,owner:str=Depends(authenticated_user)):
        valid(agent_id,session_id,run_id);query(request)
        return await request.app.state.runs.cancel(owner,session_id,run_id)
    @routes.get('/{run_id}/events')
    async def events(agent_id:str,session_id:str,run_id:str,request:Request,
                     after:Annotated[int,Query(ge=-1,le=2047)]=-1,owner:str=Depends(authenticated_user)):
        valid(agent_id,session_id,run_id);query(request,('after',))
        service=request.app.state.runs;row=service.owned(owner,session_id,run_id)
        try: await service.repair(row)
        except (AgentOSUnavailable,AgentOSMissing): raise HTTPException(503,'Terminal journal requires reconciliation')
        cursor=request.headers.get('last-event-id')
        if cursor is not None:
            if not re.fullmatch(r'\d{1,4}',cursor) or int(cursor)>2047: raise HTTPException(422,'Invalid event cursor')
            after=max(after,int(cursor))
        if service.readers.get(owner,0)>=2: raise HTTPException(429,'Stream concurrency limit',headers={'Retry-After':'5'})
        lease=str(uuid4())
        with connection(settings) as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT journal_expired,last_seq FROM message_runs WHERE run_id=?',(run_id,)).fetchone()
            if row['journal_expired']: raise HTTPException(410,'SSE journal expired; retrieve the final run result')
            count=db.execute('SELECT COUNT(*) FROM run_events WHERE run_id=?',(run_id,)).fetchone()[0]
            if count!=row['last_seq']+1: raise HTTPException(503,'SSE journal incomplete; retrieve the run result')
            if after>row['last_seq']: raise HTTPException(409,'Event cursor is ahead of the journal')
            db.execute('INSERT INTO run_readers VALUES(?,?,?)',(lease,run_id,service.clock()+130))
        service.readers[owner]=service.readers.get(owner,0)+1
        released=False
        def release_reader():
            nonlocal released
            if released: return
            released=True
            try:
                with connection(settings) as db: db.execute('DELETE FROM run_readers WHERE token=?',(lease,))
            finally:
                remaining=service.readers.get(owner,1)-1
                if remaining: service.readers[owner]=remaining
                else: service.readers.pop(owner,None)
        async def stream():
            nonlocal after
            deadline=asyncio.get_running_loop().time()+125
            heartbeat=0
            try:
                while asyncio.get_running_loop().time()<deadline:
                    try:
                        session(request)
                        row=service.owned(owner,session_id,run_id)
                    except HTTPException: return
                    with connection(settings) as db:
                        batch=db.execute('SELECT seq,payload FROM run_events WHERE run_id=? AND seq>? ORDER BY seq LIMIT 50',(run_id,after)).fetchall()
                    for item in batch:
                        try: session(request);service.owned(owner,session_id,run_id)
                        except HTTPException: return
                        after=item['seq'];data=json.loads(item['payload'])
                        data.update(run_id=run_id,session_id=session_id,event_id=after)
                        yield f'id: {after}\nevent: {data["type"]}\ndata: {json.dumps(data,ensure_ascii=False)}\n\n'
                    if not batch and row['state'] in (*TERMINAL,'paused','unrecoverable','uncertain'): return
                    now=asyncio.get_running_loop().time()
                    if now-heartbeat>=10:
                        yield ': heartbeat\n\n';heartbeat=now
                    await asyncio.sleep(0.05)
            finally: release_reader()
        return JournalResponse(stream(),release=release_reader,media_type='text/event-stream',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no','Vary':'Cookie'})
    return routes
