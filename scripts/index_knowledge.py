"""Explicit financial-document indexing; can consume Google embedding quota."""
from pathlib import Path
import argparse
import os
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-embedding-cost',action='store_true',help='Explicit authorization to consume embedding quota')
    args=parser.parse_args()
    if not args.allow_embedding_cost:parser.error('Indexing requires --allow-embedding-cost')
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False)
    if not os.getenv('GOOGLE_API_KEY'):raise SystemExit('GOOGLE_API_KEY is required')
    if not (ROOT/'app.db').exists() or not (ROOT/'sesiones.db').exists():raise SystemExit('Run setup_local.py for a new installation first')
    # Preserve all existing persistence before opening Chroma or importing the agent.
    from scripts.backup_phase2 import backup
    backup()
    os.environ.pop('FINANZAS_INDEX_KNOWLEDGE',None)
    from agentos import knowledge, KNOWLEDGE_DIR
    knowledge.insert(path=str(KNOWLEDGE_DIR),skip_if_exists=True)
    print('Indexing finished; inspect provider logs for partial document failures.')
if __name__=='__main__':main()
