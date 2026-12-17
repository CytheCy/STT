from pathlib import Path


def data_dir():
    from PySide6.QtCore import QStandardPaths

    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    path = Path(base) / "STT"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def store(name):
    from PySide6.QtCore import QSettings

    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "STT", name)


def spool_dir():
    # Prefer disk-backed cache over tmpfs for multi-hour takes.
    import os

    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    path = base / "STT"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path
