"""Explicit backed-up upgrade, preserving all authentication and conversation rows."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.backup_phase2 import backup
from apps.backend.auth import Settings, upgrade_phase3r

if __name__ == '__main__':
    destination = backup()
    upgrade_phase3r(Settings())
    print('app.db schema 3; pre-migration backup:',destination)
