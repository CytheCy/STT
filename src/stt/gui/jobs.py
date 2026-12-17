"""Run explicit file operations off-thread while Qt continues servicing audio."""

from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QProgressDialog


def run(parent, title, operation, *args):
    dialog = QProgressDialog(title, "", 0, 0, parent)
    dialog.setCancelButton(None)
    dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    dialog.setMinimumDuration(300)
    dialog.setValue(0)
    loop = QEventLoop()
    timer = QTimer(interval=10)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(operation, *args)
        timer.timeout.connect(lambda: loop.quit() if future.done() else None)
        timer.start()
        if not future.done():
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        timer.stop()
        dialog.reset()
        dialog.deleteLater()
        return future.result()
