"""Durable creation protocol: one UUID per key, no second POST after an uncertain send."""
import asyncio
import hashlib
import json
import logging
import time
from uuid import uuid4
from fastapi import HTTPException
from .agentos_client import AGENT_ID, AgentOSMissing, AgentOSUnavailable, AgentOSNotSent
from .operation_lock import operation_lock, OperationBusy

MAX_CHECKS = 5
MAX_PENDING_SECONDS = 300


def fingerprint(name):
    return hashlib.sha256(json.dumps({'agent_id': AGENT_ID, 'name': name}, sort_keys=True).encode()).hexdigest()


def key_hash(key):
    return hashlib.sha256(key.encode()).hexdigest()


class CreationService:
    def __init__(self, settings, connection, remote, *, clock=time.time):
        self.settings, self.connection, self.remote, self.clock = settings, connection, remote, clock

    def row(self, owner, agent, hashed):
        with self.connection(self.settings) as db:
            return db.execute('SELECT o.*, l.state AS link_state FROM creation_operations o JOIN conversation_links l USING(session_id) WHERE o.owner_id=? AND o.agent_id=? AND o.key_hash=?',
                              (owner, agent, hashed)).fetchone()

    def transition(self, row, state, *, error=None, checks=None, next_check=None, manual=False, sent=True):
        now = int(self.clock())
        with self.connection(self.settings) as db:
            db.execute('UPDATE creation_operations SET state=?, last_error=?, checks=?, next_check=?, manual_review=?, sent=?, updated_at=? WHERE session_id=?',
                       (state, error, row['checks'] if checks is None else checks, next_check, int(manual), int(sent), now, row['session_id']))
            db.execute("UPDATE conversation_links SET state=?, updated_at=? WHERE session_id=? AND state!='deleted'",
                       (state, now, row['session_id']))

    async def check_remote(self, row):
        try:
            result = await self.remote.get(row['session_id'], row['owner_id'])
        except (AgentOSMissing, AgentOSUnavailable) as error:
            checks = row['checks'] + 1
            manual = bool(row['manual_review']) or checks >= MAX_CHECKS or self.clock() - row['created_at'] >= MAX_PENDING_SECONDS
            self.transition(row, 'uncertain', error='remote_absent_or_inflight' if isinstance(error, AgentOSMissing) else 'remote_unavailable',
                            checks=checks, next_check=None if manual else int(self.clock()) + min(60, 5 * 2 ** (checks - 1)), manual=manual)
            return None
        self.transition(row, 'active')
        return result

    async def create(self, owner, agent, key, name):
        hashed = key_hash(key)
        async with operation_lock(self.settings, 'create:' + owner + ':' + agent + ':' + hashed):
            row = self.row(owner, agent, hashed)
            replayed = row is not None
            if row:
                if row['request_hash'] != fingerprint(name):
                    raise HTTPException(409, 'Idempotency key belongs to a different request')
                if row['link_state'] == 'deleted':
                    raise HTTPException(410, 'Creation refers to a deleted conversation')
                if row['state'] == 'active':
                    async with operation_lock(self.settings, 'session:' + row['session_id']):
                        row = self.row(owner, agent, hashed)
                        if row['link_state'] == 'deleted':
                            raise HTTPException(410, 'Creation refers to a deleted conversation')
                        try:
                            return await self.remote.get(row['session_id'], owner), True
                        except AgentOSMissing:
                            raise HTTPException(404, 'Conversation not found') from None
                        except AgentOSUnavailable:
                            raise HTTPException(503, 'Conversation service unavailable') from None
                if row['state'] in ('pending', 'uncertain') or row['sent']:
                    result = await self.check_remote(row)  # GET only, even if the previous POST may still be running.
                    if result is not None:
                        return result, True
                    raise HTTPException(503, 'Creation uncertain; reconciliation required', headers={'Retry-After': '5'})
                # Failed preflight with sent=0: no POST occurred; an explicit retry may use the SAME UUID.
            else:
                now, sid = int(self.clock()), str(uuid4())
                with self.connection(self.settings) as db:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute('INSERT INTO conversation_links VALUES (?, ?, ?, ?, ?, ?)', (sid, owner, agent, 'pending', now, now))
                    db.execute('INSERT INTO creation_operations(owner_id, agent_id, key_hash, session_id, request_hash, name, state, checks, next_check, manual_review, sent, last_error, created_at, updated_at) VALUES(?,?,?,?,?,?,?,0,?,0,0,NULL,?,?)',
                               (owner, agent, hashed, sid, fingerprint(name), name, 'pending', now + 2, now, now))
                row = self.row(owner, agent, hashed)
            # Persist uncertainty BEFORE entering any code which could submit a POST.
            self.transition(row, 'pending', next_check=int(self.clock()) + 2, sent=True)
            try:
                result = await self.remote.create(row['session_id'], owner, name)
            except AgentOSNotSent:
                self.transition(row, 'failed', error='preflight_not_sent', sent=False)
                raise HTTPException(503, 'Conversation service unavailable') from None
            except (AgentOSUnavailable, AgentOSMissing):
                self.transition(row, 'uncertain', error='response_unknown', next_check=int(self.clock()) + 2)
                result = await self.check_remote(self.row(owner, agent, hashed))
                if result is None:
                    raise HTTPException(503, 'Creation uncertain; reconciliation required', headers={'Retry-After': '5'}) from None
            self.transition(row, 'active')
            return result, replayed

    def status(self, owner, agent, hashed):
        row = self.row(owner, agent, hashed)
        if row is None:
            raise HTTPException(404, 'Creation operation not found')
        return {'session_id': row['session_id'], 'state': 'deleted' if row['link_state'] == 'deleted' else row['state'],
                'checks': row['checks'], 'manual_review': bool(row['manual_review']), 'reason': row['last_error']}

    async def reconcile(self, owner, agent, hashed, *, timeout=5):
        async with operation_lock(self.settings, 'create:' + owner + ':' + agent + ':' + hashed, timeout=timeout):
            row = self.row(owner, agent, hashed)
            if row is None:
                raise HTTPException(404, 'Creation operation not found')
            if row['state'] in ('pending', 'uncertain') and row['link_state'] != 'deleted':
                await self.check_remote(row)
            return self.status(owner, agent, hashed)

    async def reconcile_due(self):
        with self.connection(self.settings) as db:
            rows = db.execute("SELECT owner_id,agent_id,key_hash FROM creation_operations WHERE state IN ('pending','uncertain') AND manual_review=0 AND next_check<=? ORDER BY next_check LIMIT 10", (int(self.clock()),)).fetchall()
        for row in rows:
            try:
                await self.reconcile(row['owner_id'], row['agent_id'], row['key_hash'], timeout=0)
            except OperationBusy:
                continue

    async def worker(self):
        while True:
            try:
                await self.reconcile_due()
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.getLogger(__name__).warning('Reconciliation cycle unavailable')
            await asyncio.sleep(2)
