"""Authorized conversation lifecycle. The ledger is independent of Agno's tables."""
from typing import Annotated
import re
import time
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .agentos_client import AGENT_ID, AgentOSMissing, AgentOSUnavailable
from .creation_service import CreationService, key_hash
from .operation_lock import operation_lock

UUID4 = r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}'

class NameInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    name: str = Field(min_length=1, max_length=120)
    @field_validator('name')
    @classmethod
    def name_is_plain(cls, value):
        value = value.strip()
        if not value or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('Invalid name')
        return value

class EmptyInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

class Message(BaseModel):
    role: str
    content: str

class Conversation(BaseModel):
    session_id: str
    agent_id: str
    name: str
    messages: list[Message]

class ConversationList(BaseModel):
    conversations: list[Conversation]
    limit: int
    offset: int


def router(settings, connection, authenticated_user):
    routes = APIRouter()
    def reject_query(request, allowed=()):
        if any(key not in allowed for key in request.query_params):
            raise HTTPException(422, 'Invalid request')
    def agent_allowed(agent_id):
        if agent_id != AGENT_ID:
            raise HTTPException(404, 'Conversation not found')
    def valid_key(value):
        if not re.fullmatch(UUID4, value):
            raise HTTPException(422, 'Invalid idempotency key')
        return value
    def service(request):
        return CreationService(settings, connection, request.app.state.agentos, clock=request.app.state.creations.clock)
    def owned(agent_id, session_id, user_id, *, deleted=False):
        agent_allowed(agent_id)
        if not re.fullmatch(UUID4, session_id):
            raise HTTPException(404, 'Conversation not found')
        with connection(settings) as db:
            row = db.execute('SELECT * FROM conversation_links WHERE session_id=? AND owner_id=? AND agent_id=?',
                             (session_id, user_id, agent_id)).fetchone()
        if row is None or row['state'] not in (('active','deleted') if deleted else ('active',)):
            raise HTTPException(404, 'Conversation not found')
        return row
    def no_busy_run(session_id):
        with connection(settings) as db:
            row=db.execute("SELECT 1 FROM message_runs WHERE session_id=? AND state IN ('pending','active','uncertain','cancelling','unrecoverable','paused')",(session_id,)).fetchone()
        if row: raise HTTPException(409,'Conversation has an unresolved run')
    async def upstream(action):
        try:
            return await action
        except AgentOSMissing:
            raise HTTPException(404, 'Conversation not found') from None
        except AgentOSUnavailable:
            raise HTTPException(503, 'Conversation service unavailable') from None

    @routes.get('/api/agents')
    async def agents(request: Request, user_id: str = Depends(authenticated_user)):
        reject_query(request)
        await upstream(request.app.state.agentos.agent(user_id))
        return {'agents': [{'id': AGENT_ID, 'name': 'Finanzas AI'}]}

    @routes.post('/api/agents/{agent_id}/conversations', status_code=201, response_model=Conversation)
    async def create(agent_id: str, body: NameInput, request: Request, response: Response,
                     idempotency_key: Annotated[str, Header()], user_id: str = Depends(authenticated_user)):
        agent_allowed(agent_id)
        reject_query(request)
        result, replay = await service(request).create(user_id, agent_id, valid_key(idempotency_key), body.name)
        response.status_code = 200 if replay else 201
        response.headers['Idempotency-Replayed'] = 'true' if replay else 'false'
        return result

    @routes.get('/api/agents/{agent_id}/creation-operations/{key}')
    async def operation_status(agent_id: str, key: str, request: Request, user_id: str = Depends(authenticated_user)):
        agent_allowed(agent_id); reject_query(request)
        return service(request).status(user_id, agent_id, key_hash(valid_key(key)))

    @routes.post('/api/agents/{agent_id}/creation-operations/{key}/reconcile')
    async def reconcile(agent_id: str, key: str, body: EmptyInput, request: Request, user_id: str = Depends(authenticated_user)):
        agent_allowed(agent_id); reject_query(request)
        return await service(request).reconcile(user_id, agent_id, key_hash(valid_key(key)))

    @routes.get('/api/agents/{agent_id}/conversations', response_model=ConversationList)
    async def listing(agent_id: str, request: Request, limit: Annotated[int, Query(ge=1, le=50)] = 20,
                      offset: Annotated[int, Query(ge=0, le=10000)] = 0, user_id: str = Depends(authenticated_user)):
        agent_allowed(agent_id); reject_query(request, ('limit','offset'))
        with connection(settings) as db:
            rows = db.execute("SELECT session_id FROM conversation_links WHERE owner_id=? AND agent_id=? AND state='active' ORDER BY created_at DESC,session_id LIMIT ? OFFSET ?", (user_id,agent_id,limit,offset)).fetchall()
        result = []
        for row in rows:
            async with operation_lock(settings, 'session:' + row['session_id']):
                try:
                    owned(agent_id, row['session_id'], user_id)
                except HTTPException as error:
                    if error.status_code == 404:  # Deleted between list snapshot and lock acquisition.
                        continue
                    raise
                result.append(await upstream(request.app.state.agentos.get(row['session_id'], user_id)))
        return {'conversations':result,'limit':limit,'offset':offset}

    @routes.get('/api/agents/{agent_id}/conversations/{session_id}', response_model=Conversation)
    async def detail(agent_id: str, session_id: str, request: Request, user_id: str = Depends(authenticated_user)):
        reject_query(request)
        owned(agent_id, session_id, user_id)
        async with operation_lock(settings, 'session:' + session_id):
            owned(agent_id, session_id, user_id)
            return await upstream(request.app.state.agentos.get(session_id, user_id))

    @routes.patch('/api/agents/{agent_id}/conversations/{session_id}', response_model=Conversation)
    async def rename(agent_id: str, session_id: str, body: NameInput, request: Request, user_id: str = Depends(authenticated_user)):
        reject_query(request)
        owned(agent_id, session_id, user_id)
        async with operation_lock(settings, 'session:' + session_id):
            owned(agent_id, session_id, user_id)
            no_busy_run(session_id)
            return await upstream(request.app.state.agentos.rename(session_id, user_id, body.name))

    @routes.delete('/api/agents/{agent_id}/conversations/{session_id}', status_code=204)
    async def remove(agent_id: str, session_id: str, body: EmptyInput, request: Request, user_id: str = Depends(authenticated_user)):
        reject_query(request)
        owned(agent_id, session_id, user_id, deleted=True)
        async with operation_lock(settings, 'session:' + session_id):
            row = owned(agent_id, session_id, user_id, deleted=True)
            if row['state'] != 'deleted':
                no_busy_run(session_id)
                # Also wait for an Agno mutation whose HTTP caller may already have timed out.
                async with operation_lock(settings, 'remote-session:' + session_id):
                    with connection(settings) as db:
                        db.execute("UPDATE conversation_links SET state='deleted',updated_at=? WHERE session_id=? AND owner_id=? AND agent_id=? AND state='active'", (int(time.time()),session_id,user_id,agent_id))
        return None
    return routes
