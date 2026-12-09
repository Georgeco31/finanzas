"""SQLite journal transactions, terminal repair and bounded technical retention."""
import json
from fastapi import HTTPException
from .run_client import RunRemoteError

TERMINAL=('completed','failed','cancelled')

class Journal:
    def _insert(self,db,rid,kind,data,*,native_index=None):
        row=db.execute('SELECT * FROM message_runs WHERE run_id=?',(rid,)).fetchone()
        if row['journal_expired']: raise RunRemoteError()
        seq=row['last_seq']+1
        encoded=json.dumps({'type':kind,**data},ensure_ascii=False,separators=(',',':'))
        size=db.execute('SELECT COALESCE(SUM(length(CAST(payload AS BLOB))),0) FROM run_events WHERE run_id=?',(rid,)).fetchone()[0]
        limit=500_000 if native_index is not None else 1_000_000
        if seq>=(2000 if native_index is not None else 2048) or size+len(encoded.encode())>limit: raise RunRemoteError()
        total=db.execute('SELECT COALESCE(SUM(length(CAST(payload AS BLOB))),0) FROM run_events').fetchone()[0]
        if total+len(encoded.encode())>self.settings.journal_max_bytes: raise RunRemoteError()
        db.execute('INSERT INTO run_events VALUES(?,?,?,?)',(rid,seq,native_index,encoded))
        db.execute('UPDATE message_runs SET last_seq=? WHERE run_id=?',(seq,rid))

    def _terminal_checkpoint(self,stage):
        """Fault injection seam; production performs no I/O here."""

    def _finish(self,db,rid,state,*,content=None,error=None,verified=False):
        row=db.execute('SELECT * FROM message_runs WHERE run_id=?',(rid,)).fetchone()
        if row['state'] in TERMINAL and row['state']!=state: raise RunRemoteError()
        if row['journal_expired']: return
        records=[json.loads(r[0]) for r in db.execute('SELECT payload FROM run_events WHERE run_id=? ORDER BY seq',(rid,))]
        endings=[x for x in records if x['type'] in TERMINAL]
        if len(endings)>1 or any(x['type']!=state for x in endings): raise RunRemoteError()
        complete=bool(row['events_complete'] and (row['native_terminal_index'] is not None or not row['remote_claimed']))
        db.execute('UPDATE message_runs SET events_complete=? WHERE run_id=?',(int(complete),rid))
        text=row['content'] if content is None else content
        snapshot={'content':text,'state':state,'events_complete':complete}
        snapshots=[x for x in records if x['type']=='snapshot' and x.get('state')==state and x.get('content')==text]
        # Preserve existing identifiers. A legacy terminal without a snapshot is repaired
        # before replay; no second logical terminal event is added.
        if endings and not snapshots: raise RunRemoteError()
        self._terminal_checkpoint('before_snapshot')
        if not snapshots: self._insert(db,rid,'snapshot',snapshot)
        self._terminal_checkpoint('after_snapshot')
        if not endings:
            self._insert(db,rid,state,{'state':state,'message':{'completed':'Respuesta completada.','failed':'No se pudo completar la respuesta.','cancelled':'La ejecución se canceló.'}[state]})
        self._terminal_checkpoint('after_terminal')
        db.execute('UPDATE message_runs SET state=?,content=?,error=?,verified=?,terminal_ready=1,terminal_at=COALESCE(terminal_at,?),updated_at=? WHERE run_id=?',
                   (state,text,error,int(verified or row['verified']),int(self.clock()),int(self.clock()),rid))
        db.execute('DELETE FROM run_reorder WHERE run_id=?',(rid,))

    def finish(self,rid,state,**kwargs):
        with self.connection(self.settings) as db:
            db.execute('BEGIN IMMEDIATE');self._finish(db,rid,state,**kwargs)

    def terminal_needs_repair(self,row):
        if row['journal_expired'] or row['state'] not in TERMINAL: return False
        with self.connection(self.settings) as db:
            types=[(r['seq'],json.loads(r['payload'])) for r in db.execute('SELECT seq,payload FROM run_events WHERE run_id=?',(row['run_id'],))]
        endings=[(i,x) for i,x in types if x['type'] in TERMINAL]
        snapshots=[i for i,x in types if x['type']=='snapshot' and x.get('state')==row['state'] and x.get('content')==row['content']]
        return len(endings)!=1 or endings[0][1]['type']!=row['state'] or not snapshots or min(snapshots)>endings[0][0]

    async def repair(self,row):
        if row['state'] not in TERMINAL: return
        if not self.terminal_needs_repair(row):
            with self.connection(self.settings) as db: db.execute('UPDATE message_runs SET terminal_ready=1 WHERE run_id=?',(row['run_id'],))
            return
        if not row['remote_claimed'] and row['state'] in ('failed','cancelled') and row['verified']:
            self.finish(row['run_id'],row['state'],error=row['error'],verified=True)
        elif not await self.reconcile(row): raise RunRemoteError()

    def storage_admission(self,db):
        used=db.execute('SELECT COALESCE(SUM(length(CAST(payload AS BLOB))),0) FROM run_events').fetchone()[0]
        busy=db.execute("SELECT COUNT(*) FROM message_runs WHERE state NOT IN ('completed','failed','cancelled')").fetchone()[0]
        pages=db.execute('PRAGMA page_count').fetchone()[0]-db.execute('PRAGMA freelist_count').fetchone()[0]
        disk=pages*db.execute('PRAGMA page_size').fetchone()[0]
        if used+(busy+1)*1_000_000>self.settings.journal_max_bytes or disk+(busy+1)*1_000_000>self.settings.database_max_bytes:
            raise HTTPException(507,'Streaming storage capacity reached')

    def cleanup(self,*,dry_run=False,limit=100):
        """Purge whole terminal journals, never results or conversations; bounded batch."""
        now=self.clock()
        with self.connection(self.settings) as db:
            db.execute('BEGIN IMMEDIATE')
            if not dry_run: db.execute('DELETE FROM run_readers WHERE expires_at<=?',(now,))
            rows=db.execute("SELECT * FROM message_runs r WHERE journal_expired=0 AND terminal_at<=? AND state IN ('completed','failed','cancelled') AND NOT EXISTS(SELECT 1 FROM run_readers x WHERE x.run_id=r.run_id AND x.expires_at>?) ORDER BY terminal_at LIMIT ?",
                            (now-self.settings.journal_retention_seconds,now,min(max(limit,1),100))).fetchall()
            # Do not hide an incomplete historical closure by purging it.
            ids=[r['run_id'] for r in rows if not self.terminal_needs_repair(r)]
            if not dry_run:
                for rid in ids:
                    db.execute('DELETE FROM run_events WHERE run_id=?',(rid,))
                    db.execute('DELETE FROM run_reorder WHERE run_id=?',(rid,))
                    db.execute('UPDATE message_runs SET journal_expired=1 WHERE run_id=?',(rid,))
            return ids
