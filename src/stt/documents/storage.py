import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def atomic(path):
    target = Path(path).resolve()
    temp = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    try:
        with temp:
            yield temp
            temp.flush()
            os.fsync(temp.fileno())
        if target.exists():
            os.chmod(temp.name, target.stat().st_mode & 0o777)
        os.replace(temp.name, target)
    finally:
        Path(temp.name).unlink(missing_ok=True)
