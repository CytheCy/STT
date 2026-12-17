import json
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QFileDialog, QMessageBox

from stt.documents.recovery import Recovery
from stt.documents.text import Text
from stt.integration.local import data_dir

from .jobs import run

FILTER = "Plain text (*.txt);;Markdown (*.md *.markdown);;All files (*)"
B = QMessageBox.StandardButton


class Documents(QObject):
    def __init__(self, window, edit, prefs):
        super().__init__(window)
        self.win, self.edit, self.prefs = window, edit, prefs
        self.path = None
        self.text = Text()
        self.recovery = None
        self.timer = QTimer(self, singleShot=True, interval=2000)
        self.timer.timeout.connect(self.snapshot)
        self.edit.textChanged.connect(self.changed)
        self.edit.document().modificationChanged.connect(window.setWindowModified)
        self.title()
        try:
            self.recovery = Recovery(data_dir())
        except OSError as e:
            self.warn(e)

    def warn(self, e):
        self.win.notice(f"Document recovery unavailable. {e}")

    def changed(self):
        if not self.timer.isActive():
            self.timer.start()

    def snapshot(self):
        if not self.recovery:
            return
        try:
            self.recovery.check()
            if self.edit.document().isModified():
                if self.recovery.pending:
                    self.timer.start()
                    return
                self.recovery.snapshot(self.text, self.content())
                QTimer.singleShot(500, self, self.check_snapshot)
            else:
                self.clear()
        except OSError as e:
            self.warn(e)

    def check_snapshot(self):
        if self.recovery:
            try:
                self.recovery.check()
                if self.recovery.pending:
                    QTimer.singleShot(500, self, self.check_snapshot)
            except OSError as e:
                self.warn(e)

    def startup(self):
        if self.recovery:
            for path in self.recovery.abandoned():
                result = QMessageBox.question(
                    self.win,
                    "Recover document",
                    "Restore unsaved text from a previous session? Cancel keeps it for later.",
                    B.Yes | B.Discard | B.Cancel,
                    B.Yes,
                )
                try:
                    if result == B.Yes:
                        self.replace(Text.read(path))
                        self.edit.document().setModified(True)
                        self.snapshot()
                        self.recovery.check(wait=True)
                        if self.recovery.path.exists():
                            path.unlink()
                        return
                    if result == B.Discard:
                        path.unlink()
                except (OSError, UnicodeError) as e:
                    self.warn(e)
                    return
        last = self.prefs.get("last")
        if self.prefs.get("restore") and last:
            self.open(last)

    def clear(self):
        self.timer.stop()
        if self.recovery:
            try:
                self.recovery.clear()
            except OSError as e:
                self.warn(e)

    def close(self):
        self.clear()
        if self.recovery:
            self.recovery.close()
            self.recovery = None

    def title(self):
        self.win.setWindowTitle(f"{self.path.name if self.path else 'Untitled'}[*] — STT")
        self.win.setWindowModified(self.edit.document().isModified())

    def content(self):
        # toPlainText converts non-breaking spaces to spaces.
        return self.edit.document().toRawText().replace("\u2029", "\n")

    def confirm(self):
        if self.win.speech.session:
            self.win.notice(
                "Stop dictation and wait for pending speech before switching documents."
            )
            return False
        if not self.edit.document().isModified() or not self.prefs.get("confirm"):
            return True
        choice = QMessageBox.question(
            self.win,
            "Unsaved changes",
            "Save changes to this document?",
            B.Save | B.Discard | B.Cancel,
            B.Save,
        )
        return choice == B.Discard or (choice == B.Save and self.save())

    def replace(self, text, path=None):
        if self.win.speech.session:
            self.win.speech.cancel()
        self.clear()
        self.win.speech.phrases.reset()
        if self.win.review_window:
            self.win.review_window.refresh()
        self.text, self.path = text, path
        self.edit.setPlainText(text.content)
        self.edit.document().setModified(False)
        self.remember()
        self.title()

    def new(self):
        if self.confirm():
            self.replace(Text())

    def recent(self):
        try:
            paths = json.loads(self.prefs.get("recent"))
            return (
                paths if isinstance(paths, list) and all(isinstance(p, str) for p in paths) else []
            )
        except ValueError:
            return []

    def remember(self):
        self.prefs.set("last", str(self.path or ""))
        if self.path:
            self.prefs.set("directory", str(self.path.parent))
            paths = [str(self.path)] + [p for p in self.recent() if p != str(self.path)]
            self.prefs.set("recent", json.dumps(paths[:10]))

    def open(self, path=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self.win,
                "Open document",
                self.prefs.get("directory"),
                "Documents (*.txt *.md *.markdown);;All files (*)",
            )
        if path and self.confirm():
            try:
                text = run(self.win, "Opening document…", Text.read, path)
                self.replace(text, Path(path))
            except (OSError, UnicodeError) as e:
                QMessageBox.warning(self.win, "Cannot open UTF-8 document", str(e))

    def save(self, as_new=False):
        path = self.path
        if as_new or not path:
            dialog = QFileDialog(
                self.win, "Save document", str(path or self.prefs.get("directory")), FILTER
            )
            dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
            markdown = bool(path and path.suffix.lower() in (".md", ".markdown"))
            if markdown:
                dialog.selectNameFilter("Markdown (*.md *.markdown)")
            dialog.setDefaultSuffix("md" if markdown else "txt")
            dialog.filterSelected.connect(
                lambda f: dialog.setDefaultSuffix("md" if f.startswith("Markdown") else "txt")
            )
            if not dialog.exec():
                return False
            path = Path(dialog.selectedFiles()[0])
        try:
            revision = self.edit.document().revision()
            run(self.win, "Saving document…", self.text.save, path, self.content())
        except (OSError, UnicodeError) as e:
            QMessageBox.warning(self.win, "Could not save document", str(e))
            return False
        self.path = path
        self.remember()
        if revision == self.edit.document().revision():
            self.edit.document().setModified(False)
            self.clear()
        self.title()
        return True
