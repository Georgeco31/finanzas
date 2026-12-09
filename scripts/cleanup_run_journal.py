"""Local technical journal cleanup. Dry-run by default; no public administration API."""
from pathlib import Path
import argparse
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from apps.backend.auth import Settings,connection
from apps.backend.run_service import RunService
from scripts.backup_phase2 import backup

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--retention-seconds',type=int,default=604800)
    args=parser.parse_args()
    settings=Settings(journal_retention_seconds=args.retention_seconds)
    if not settings.db_path.is_file(): raise SystemExit('Existing schema-5 app.db required')
    if args.apply: backup()
    with connection(settings) as db:
        if db.execute('PRAGMA user_version').fetchone()[0]!=5: raise SystemExit('Schema 5 required; migrate with a backup first')
    service=RunService(settings,connection,lambda:None)
    ids=service.cleanup(dry_run=not args.apply)
    print(('Purged' if args.apply else 'Eligible'),len(ids),'terminal technical journals; results retained')
if __name__=='__main__': main()
