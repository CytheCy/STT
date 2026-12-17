from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from PySide6.QtCore import QLockFile


class Recovery:
    """Lock each window's snapshot so parallel instances never claim live work."""

    def __init__(self, directory):
        self.path = directory / (uuid4().hex + ".draft")
        self.lock = self.acquire(self.path)
        if not self.lock:
            raise OSError("Cannot lock recovery file.")
        self.worker = ThreadPoolExecutor(1, "STT recovery")
        self.pending = None

    @staticmethod
    def acquire(path):
        lock = QLockFile(str(path) + ".lock")
        lock.setStaleLockTime(0)
        return lock if lock.tryLock(0) else None

    def abandoned(self):
        for path in self.path.parent.glob("*.draft"):
            if path == self.path:
                continue
            lock = self.acquire(path)
            if lock:
                try:
                    if path.exists():
                        yield path
                finally:
                    lock.unlock()

    def snapshot(self, text, content):
        self.check()
        if not self.pending:
            self.pending = self.worker.submit(text.save, self.path, content)

    def check(self, wait=False):
        if self.pending and (wait or self.pending.done()):
            future, self.pending = self.pending, None
            future.result()

    def clear(self):
        self.check(wait=True)
        self.path.unlink(missing_ok=True)

    def close(self):
        self.worker.shutdown()
        self.lock.unlock()
