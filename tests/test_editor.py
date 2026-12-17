from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QSpinBox

from stt.audio.controller import State
from stt.documents.recovery import Recovery
from stt.documents.text import Text
from stt.gui.preferences import Settings
from stt.settings import Preferences


def test_start_shutdown(window):
    assert window.isVisible()
    assert window.rec.state == State.IDLE and window.rec.endpoint is None
    assert not window.edit.document().isModified()
    assert window.close()
    assert not window.isVisible()


@pytest.mark.parametrize("name", ["test.txt", "draft.md", "notes.markdown"])
def test_document_round_trip(window, tmp_path, name):
    path = tmp_path / name
    raw = "\ufeff# Heading  \r\n\r\n*é* \u2029**text**\u00a0🌻\n\tend  \r\n"
    path.write_bytes(raw.encode())
    window.docs.open(path)
    assert not window.edit.document().isModified()
    assert window.docs.save()
    assert path.read_bytes() == raw.encode()
    assert window.docs.recent() == [str(path)]
    window.docs.new()
    assert window.edit.toPlainText() == "" and not window.docs.path
    assert window.prefs.get("directory") == str(tmp_path)


def test_failure_retains_original(window, tmp_path, monkeypatch):
    path = tmp_path / "existing"
    path.write_text("original")
    window.docs.open(path)
    window.edit.insertPlainText("change")

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", fail)
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    assert not window.docs.save()
    warning.assert_called_once()
    assert path.read_text() == "original"
    assert window.edit.document().isModified()


def test_discard_cancel(window, monkeypatch):
    window.edit.insertPlainText("draft")
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Cancel)
    window.docs.new()
    assert window.docs.content() == "draft"
    assert not window.close()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Discard)
    window.docs.new()
    assert not window.edit.document().isModified()
    assert window.docs.content() == ""


def test_recovery(window, monkeypatch):
    docs = window.docs
    other = Recovery(docs.recovery.path.parent)
    other.snapshot(Text(), "unsaved text")
    other.check(True)
    assert list(docs.recovery.abandoned()) == []
    other.close()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    docs.startup()
    assert docs.content() == "unsaved text"
    assert window.edit.document().isModified()
    assert not other.path.exists()
    assert docs.recovery.path.read_text() == "unsaved text"
    window.prefs.set("confirm", False)
    docs.new()
    assert not docs.recovery.path.exists()


def test_automatic_snapshot(window, qtbot):
    window.docs.timer.setInterval(20)
    window.edit.insertPlainText("survive")
    path = window.docs.recovery.path
    qtbot.waitUntil(path.exists)
    assert path.read_text() == "survive"


def test_settings(window):
    dlg = Settings(window)
    dlg.findChildren(QSpinBox)[0].setValue(18)
    dlg.accept()
    window.apply()
    assert Preferences().get("size") == 18 and window.edit.font().pointSize() == 18
    assert not window.edit.document().isModified()
    window.prefs.set("mic", "some id")
    assert Preferences().get("mic") == "some id"
    assert not Preferences().user.contains("mic")


def test_clipboard(window, monkeypatch, qapp):
    if qapp.platformName() != "offscreen":
        clipboard = Mock()
        monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    window.edit.insertPlainText("Hello\n🌎")
    window.copy_all()
    if qapp.platformName() == "offscreen":
        assert qapp.clipboard().text() == "Hello\n🌎"
        window.edit.paste()
        assert window.docs.content() == "Hello\n🌎Hello\n🌎"
    else:
        clipboard.setText.assert_called_once_with("Hello\n🌎")


def test_shortcuts(window, qtbot):
    e = window.edit
    qtbot.keyClicks(e, "one two")
    assert e.document().isModified()
    qtbot.keyClick(e, Qt.Key_Z, Qt.ControlModifier)
    assert window.docs.content() == ""
    qtbot.keyClick(e, Qt.Key_Z, Qt.ControlModifier | Qt.ShiftModifier)
    assert window.docs.content() == "one two"
    qtbot.keyClick(e, Qt.Key_A, Qt.ControlModifier)
    assert e.textCursor().selectedText() == "one two"
    qtbot.keyClick(e, Qt.Key_F, Qt.ControlModifier)
    assert window.search.isVisible()
    window.query.setText("two")
    qtbot.keyClick(window.query, Qt.Key_Return)
    assert e.textCursor().selectedText() == "two"
    qtbot.keyClick(window.query, Qt.Key_Escape)
    assert not window.search.isVisible()
    window.prefs.set("confirm", False)
    qtbot.keyClick(e, Qt.Key_N, Qt.ControlModifier)
    assert window.docs.content() == ""


def test_record_shortcuts(window, qtbot):
    for key, state in [
        (Qt.Key_F9, State.RECORDING),
        (Qt.Key_F10, State.PAUSED),
        (Qt.Key_F10, State.RECORDING),
        (Qt.Key_F9, State.IDLE),
    ]:
        qtbot.keyClick(window.edit, key)
        assert window.rec.state == state


def test_large_document(window, tmp_path):
    path = tmp_path / "novel.txt"
    path.write_text(("word " * 20 + "\n") * 5000)
    window.docs.open(path)
    window.count()
    assert "100,000 words" in window.counts.text()
    window.edit.insertPlainText("first ")
    assert window.docs.save()
    assert path.read_text().startswith("first ")


def test_save_as(window, monkeypatch, tmp_path, qtbot):
    target = tmp_path / "new.md"
    dialog = Mock()
    dialog.selectedFiles.return_value = [str(target)]
    monkeypatch.setattr("stt.gui.documents.QFileDialog", Mock(return_value=dialog))
    window.edit.insertPlainText("# Hello")
    qtbot.keyClick(window.edit, Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
    assert target.read_text() == "# Hello"
    window.edit.insertPlainText(" world")
    qtbot.keyClick(window.edit, Qt.Key_S, Qt.ControlModifier)
    assert target.read_text() == "# Hello world"


def test_restore_previous(window, tmp_path):
    target = tmp_path / "old.txt"
    target.write_text("restore")
    window.prefs.set("restore", True)
    window.prefs.set("last", str(target))
    window.docs.startup()
    assert window.docs.content() == "restore"


def test_invalid_utf8(window, tmp_path, monkeypatch):
    path = tmp_path / "bad.txt"
    path.write_bytes(b"\xff")
    window.edit.setPlainText("valid")
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    window.docs.open(path)
    warning.assert_called_once()
    assert window.docs.content() == "valid"
