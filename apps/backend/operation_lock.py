"""Process-safe advisory locks, released by the kernel on exit. Local macOS/Linux only."""
from contextlib import asynccontextmanager
from pathlib import Path
import asyncio
import fcntl
import hashlib
import os
import time

class OperationBusy(Exception):
    pass


@asynccontextmanager
async def operation_lock(settings, resource, *, timeout=5):
    directory = settings.db_path.parent / '.finanzas-locks'
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink():
        raise RuntimeError('Unsafe lock directory')
    name = hashlib.sha256(resource.encode()).hexdigest()
    fd = os.open(directory / name, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    acquired = False
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise OperationBusy()
                await asyncio.sleep(0.01)
        yield
    finally:
        if acquired:
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
