"""Manual GET-only reconciliation. Owner is read from app.db, never supplied by the operator."""
from pathlib import Path
import argparse
import asyncio
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from apps.backend.auth import Settings, connection
from apps.backend.agentos_client import AgentOSClient, InternalSettings
from apps.backend.creation_service import CreationService
from apps.backend.startup import verify_private_startup
from scripts.backup_phase2 import backup

async def reconcile(session_id):
    settings=Settings()
    with connection(settings) as db:
        row=db.execute('SELECT owner_id,agent_id,key_hash FROM creation_operations WHERE session_id=?',(session_id,)).fetchone()
    if row is None:
        raise SystemExit('Creation operation not found; historical sessions cannot be adopted')
    config=InternalSettings.from_env()
    if config.base_url != 'http://127.0.0.1:7777':
        raise SystemExit('Only the protected 127.0.0.1:7777 server is supported')
    adapter=AgentOSClient(config)
    try:
        await verify_private_startup(adapter)
        backup()  # No state change before a consistent backup.
        result=await CreationService(settings,connection,adapter).reconcile(row['owner_id'],row['agent_id'],row['key_hash'])
        print('Reconciliation state:',result['state'],'; manual review:',result['manual_review'])
    finally:
        await adapter.close()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session-id',required=True)
    asyncio.run(reconcile(parser.parse_args().session_id))
