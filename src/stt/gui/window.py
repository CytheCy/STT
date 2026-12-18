import os

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QFont, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from stt.audio.controller import Recorder, State
from stt.audio.devices import Devices
from stt.settings import Preferences

from .documents import Documents
from .preferences import Settings
from .recording import Controls
from .widgets import DeviceLabel, button, icon


class Window(QMainWindow):
    def __init__(self, devices=None, recorder=None):
        super().__init__()
        self.prefs = Preferences()
        self.launch_key = self.prefs.get("mic")
        self.devices = devices or Devices()
        self.rec = recorder or Recorder(self.devices)
        self.setWindowIcon(icon("audio-input-microphone", "MediaPlay"))
        from .lexicon import Editor

        self.edit = Editor()
        self.edit.setAccessibleName("Document")
        self.edit.setFrameStyle(QFrame.Shape.NoFrame)
        self.edit.setCursorWidth(2)
        self.placeholder_palette()
        self.edit.setPlaceholderText("Start writing or open a document…")
        self.build_status()
        self.docs = Documents(self, self.edit, self.prefs)
        self.menuBar().addMenu("&Tools").addAction("Recognition &Lab…", self.open_lab)
        self.build_toolbar()
        self.build_find()
        self.controls = Controls(self.rec, self.prefs, self)
        self.controls.status.connect(self.update_status)
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for w in (self.search, self.edit, self.controls):
            layout.addWidget(w)
        self.count_timer = QTimer(self, interval=240, singleShot=True)
        self.count_timer.timeout.connect(self.count)
        self.edit.textChanged.connect(self.count_timer.start)
        self.count()
        self.apply()
        self.restore()
        self.edit.setFocus()
        self.speech = self.controls.speech
        self.speech.changed.connect(lambda: self.profile.setEnabled(not self.speech.session))
        self.review_window = None
        from .lexicon import Vocabulary

        self.vocabulary = self.speech.vocabulary = Vocabulary(self, self.vocabulary_button)
        if os.environ.get("STT_COMPARE_PHRASES") == "1":
            view = QPlainTextEdit(self)
            view.setWindowFlag(Qt.WindowType.Tool)
            view.setWindowTitle("Last phrase comparison — private")
            view.setReadOnly(True)
            view.resize(420, 260)
            view.show()
            self.speech.committed.connect(
                lambda msg: view.setPlainText(f"Raw\n{msg['raw']}\n\nInserted\n{msg['inserted']!r}")
            )
            self.speech.finished.connect(view.clear)
        QTimer.singleShot(0, self, self.startup)

    def open_lab(self):
        if self.speech.session or self.rec.state in (State.RECORDING, State.PLAYING):
            self.notice("Finish capture or playback before opening Recognition Lab.")
            return
        import sqlite3

        from .lab import Lab

        try:
            self.speech.unload()
            dialog = Lab(self)
        except (OSError, ValueError, sqlite3.Error):
            self.notice("Cannot open private Lab storage. Check local data and permissions.")
            return
        dialog.exec()
        dialog.deleteLater()

    def startup(self):
        self.docs.startup()
        if self.prefs.get("listen"):
            from stt.audio.devices import identity, stored_device

            key = self.launch_key
            if key and identity(self.devices.get(key)) != stored_device(key)[0]:
                self.notice("Preferred microphone unavailable. Select it and start manually.")
                return
            self.controls.mode.setCurrentIndex(0)
            self.speech.start(key)

    def placeholder_palette(self):
        pal = self.edit.palette()
        color = self.palette().text().color()
        if hasattr(self, "profile"):
            self.profile.setPalette(self.palette())
        color.setAlphaF(0.7)
        pal.setColor(pal.ColorRole.PlaceholderText, color)
        self.edit.setPalette(pal)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.PaletteChange and hasattr(self, "edit"):
            self.placeholder_palette()

    def restore(self):
        p = self.prefs
        area = self.screen().availableGeometry()
        self.resize(QSize(1000, 720).boundedTo(area.size()))
        if p.get("remember") and isinstance(saved := p.local.value("geometry"), QByteArray):
            self.restoreGeometry(saved)
            area = self.screen().availableGeometry()
            if not self.isMaximized():
                self.resize(self.size().boundedTo(area.size()))
                if not area.intersects(self.frameGeometry()):
                    self.move(area.topLeft())
        maximize = p.get("startup") == "Maximized" or (
            p.get("startup") == "Remember last state" and p.get("maximized")
        )
        self.setWindowState(
            Qt.WindowState.WindowMaximized if maximize else Qt.WindowState.WindowNoState
        )

    def apply(self):
        modified = self.edit.document().isModified()
        p = self.prefs
        font = QFont(p.get("font")) if p.get("font") else self.font()
        font.setPointSize(p.get("size"))
        self.edit.setFont(font)
        self.edit.document().setDocumentMargin(p.get("margin"))
        mode = QPlainTextEdit.LineWrapMode
        self.edit.setLineWrapMode(mode.WidgetWidth if p.get("wrap") else mode.NoWrap)
        self.controls.apply()
        self.profile.setCurrentText(p.get("profile"))
        self.edit.document().setModified(modified)

    def build_toolbar(self):
        bar = QToolBar("Document")
        self.addToolBar(bar)
        bar.setMovable(False)
        bar.setFloatable(False)
        bar.setIconSize(QSize(22, 22))
        bar.setStyleSheet(
            "QToolBar {border: none; padding: 4px 8px; spacing: 4px;} QToolButton {padding: 6px;}"
        )

        def item(title, name, fallback, key, slot):
            a = QAction(icon(name, fallback), title, self)
            a.setShortcut(key)
            a.setToolTip(f"{title} ({key})")
            a.triggered.connect(lambda: slot())
            bar.addAction(a)
            bar.widgetForAction(a).setAccessibleName(title)
            return a

        item("New document", "document-new", "FileIcon", "Ctrl+N", self.docs.new)
        op = item("Open document", "document-open", "DialogOpenButton", "Ctrl+O", self.docs.open)
        menu = QMenu("Recent documents", self)
        menu.aboutToShow.connect(lambda: self.recent(menu))
        widget = bar.widgetForAction(op)
        widget.setMenu(menu)
        widget.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        item("Save", "document-save", "DialogSaveButton", "Ctrl+S", self.docs.save)
        item(
            "Save As",
            "document-save-as",
            "DialogSaveButton",
            "Ctrl+Shift+S",
            lambda: self.docs.save(True),
        )
        bar.addSeparator()
        item("Copy All", "edit-copy", "FileDialogDetailedView", "Ctrl+Shift+C", self.copy_all)
        for title, name, fb, key, fn, signal in [
            ("Undo", "edit-undo", "ArrowBack", "Ctrl+Z", self.edit.undo, self.edit.undoAvailable),
            (
                "Redo",
                "edit-redo",
                "ArrowForward",
                "Ctrl+Shift+Z",
                self.edit.redo,
                self.edit.redoAvailable,
            ),
        ]:
            action = item(title, name, fb, key, fn)
            action.setEnabled(False)
            signal.connect(action.setEnabled)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)
        item("Find", "edit-find", "FileDialogContentsView", "Ctrl+F", self.show_find)
        from stt.cleanup.models import PROFILES

        from .cleanup_settings import combo

        self.profile = combo(PROFILES)
        self.profile.setAccessibleName("Dictation profile")
        self.profile.setToolTip("Dictation profile")
        self.profile.activated.connect(
            lambda: self.prefs.set("profile", self.profile.currentText())
        )
        bar.addWidget(self.profile)
        item(
            "Review dictation",
            "stt-review",
            "FileDialogContentsView",
            "Ctrl+Shift+R",
            self.review,
        )
        vocabulary = item(
            "Vocabulary",
            "stt-vocabulary",
            "FileDialogListView",
            "Ctrl+Shift+V",
            lambda: self.vocabulary.manage(),
        )
        self.vocabulary_button = bar.widgetForAction(vocabulary)
        item("Settings", "configure", "FileDialogInfoView", "Ctrl+,", self.settings)

    def recent(self, menu):
        menu.clear()
        menu.addSection("Recent documents")
        for path in self.docs.recent():
            menu.addAction(path.replace("&", "&&")).triggered.connect(
                lambda checked=False, p=path: self.docs.open(p)
            )
        if not self.docs.recent():
            menu.addAction("No recent documents").setEnabled(False)

    def build_find(self):
        self.search = QWidget()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Find in document")
        self.query.setAccessibleName("Find text")
        self.query.returnPressed.connect(self.find)
        self.result = QLabel()
        row = QHBoxLayout(self.search)
        row.addWidget(self.query)
        row.addWidget(self.result)
        row.addWidget(button("", "go-up", "ArrowUp", "Previous match", lambda: self.find(True)))
        row.addWidget(button("", "go-down", "ArrowDown", "Next match", self.find))
        row.addWidget(
            button("", "window-close", "DialogCloseButton", "Close search", self.hide_find)
        )
        QShortcut("Esc", self, activated=self.escape)
        self.search.hide()

    def escape(self):
        if self.search.isVisible():
            self.hide_find()
        elif self.speech.session:
            self.speech.cancel()

    def show_find(self):
        self.search.show()
        self.query.setFocus()
        self.query.selectAll()

    def hide_find(self):
        self.search.hide()
        self.edit.setFocus()

    def find(self, backwards=False):
        flags = QTextDocument.FindFlag.FindBackward if backwards else QTextDocument.FindFlag(0)
        query = self.query.text()
        cursor = self.edit.textCursor()
        if query and not self.edit.find(query, flags):
            self.edit.moveCursor(
                QTextCursor.MoveOperation.End if backwards else QTextCursor.MoveOperation.Start
            )
            if not self.edit.find(query, flags):
                self.edit.setTextCursor(cursor)
                self.result.setText("No matches")
                return
        self.result.clear()

    def copy_all(self):
        QApplication.clipboard().setText(self.docs.content())

    def review(self):
        from .cleanup_settings import Review

        if self.review_window is None:
            self.review_window = Review(self)
            self.speech.started.connect(self.review_window.refresh)
            self.speech.committed.connect(self.review_window.refresh)
        self.review_window.refresh()
        self.review_window.show()
        self.review_window.raise_()

    def settings(self):
        dialog = Settings(self)
        if dialog.exec() or dialog.model_changed:
            self.apply()
        dialog.deleteLater()

    def build_status(self):
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        self.counts, self.state, self.device = QLabel(), QLabel(), DeviceLabel()
        self.device.setTextFormat(Qt.TextFormat.PlainText)
        self.device.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.device.setMinimumWidth(80)
        for w in (self.counts, self.state, self.device):
            w.setMargin(4)
            bar.addWidget(w, int(w is self.device))
        bar.addPermanentWidget(QLabel("Offline   "))

    def update_status(self, state, name):
        self.state.setText(state)
        self.device.setToolTip(name)
        self.device.fit()

    def notice(self, message):
        self.statusBar().showMessage(message, 12000)

    def count(self):
        text = self.docs.content()
        self.counts.setText(f"{len(text.split()):,} words    {len(text):,} characters")

    def closeEvent(self, event):
        if self.speech.session:
            from .dictation import Phase

            if self.speech.phase == Phase.RETRY:
                self.notice(
                    "Speech held. Choose Retry speech or press Esc to discard before closing."
                )
                event.ignore()
                return
            self.speech.stop()
            if self.speech.session:
                self.notice(
                    "Finishing dictation. Close again after processing or press Esc to cancel pending speech."
                )
                event.ignore()
                return
        self.rec.pause()
        if self.rec.state == State.PLAYING:
            self.rec.stop()
        if not self.docs.confirm():
            event.ignore()
            return
        if self.rec.unsaved and not self.controls.confirm():
            event.ignore()
            return
        self.speech.unload()
        self.rec.discard()
        self.vocabulary.close()
        self.docs.close()
        self.prefs.local.setValue("geometry", self.saveGeometry())
        self.prefs.set("maximized", self.isMaximized())
        self.prefs.sync()
        event.accept()
