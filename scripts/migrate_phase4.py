from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.backup_phase2 import backup
from apps.backend.auth import Settings,upgrade_phase4
if __name__=='__main__':
    destination=backup()
    upgrade_phase4(Settings())
    print('Schema 4; backup:',destination)
