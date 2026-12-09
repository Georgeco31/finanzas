"""Explicit app.db-only migration after a consistent backup of ALL existing persistence."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.backup_phase2 import backup
from apps.backend.auth import Settings, upgrade_phase3

if __name__ == '__main__':
    destination = backup()
    upgrade_phase3(Settings())
    print('app.db upgraded to schema 2. Legacy databases were not migrated.')
    print('Pre-migration backup:', destination)
