"""GUI-thread session owner. One pipe request outstanding, one ordered result stream."""

import json
import sys
from enum import StrEnum
from importlib.util import find_spec
from time import perf_counter
from uuid import uuid4

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from stt.audio.controller import State
from stt.cleanup.engine import boundary
from stt.recognition import models
from stt.recognition.backlog import Backlog, Journal

from .phrases import Phrases, context, selected, write


class Phase(StrEnum):
    UNAVAILABLE = "Recognition unavailable"
    MISSING = "Model missing or damaged"
    LOADING = "Loading speech model"
    READY = "Ready to dictate"
    LISTENING = "Listening"
    SPEECH = "Speech detected"
    PAUSED = "Paused"
    FINISHING = "Finishing dictation"
    STOPPED = "Stopped"
    DISCONNECTED = "Microphone disconnected"
    RETRY = "Speech held · F9 retry or Esc discard"
    ERROR = "Recognition error"


def availability():
    if not find_spec("sherpa_onnx"):
        return Phase.UNAVAILABLE
    try:
        return Phase.MISSING if models.status(models.location()) else Phase.READY
    except OSError:
        return Phase.UNAVAILABLE


def available_model(key):
    if key == models.DEFAULT:
        return availability()
    if key not in models.CATALOG or not find_spec("sherpa_onnx"):
        return Phase.UNAVAILABLE
    try:
        if models.runtime_issue(key):
            return Phase.UNAVAILABLE
        return Phase.MISSING if models.status(models.path_for(key), key) else Phase.READY
    except OSError:
        return Phase.UNAVAILABLE


def insert(anchor, text):
    addition, suffix = boundary(text.strip(), *context(anchor))
    if addition:
        write(anchor, addition, suffix)
    return addition


class Dictation(QObject):
    switched = Signal(bool)
    switching = False
    started = Signal()
    changed = Signal()
    notice = Signal(str)
    committed = Signal(object)
    finished = Signal()

    def __init__(self, rec, edit, prefs, parent):
        super().__init__(parent)
        self.rec, self.edit, self.prefs = rec, edit, prefs
        self.phrases = Phrases(self)
        self.profile_override = None
        self.policy = selected(prefs)
        self.phase = available_model(self.prefs.speech()["model"])
        self.session = None
        self.measurements = {}
        self.runtime_version = None
        self.process = None
        self.opts = None
        self.loaded = self.processing = self.busy = False
        self.timer = QTimer(self, interval=20)
        self.timer.timeout.connect(self.pump)
        self.watch = QTimer(self, interval=90000, singleShot=True)
        self.watch.timeout.connect(self.failure)
        rec.changed.connect(self.capture_changed)
        rec.problem.connect(self.problem)

    @property
    def status(self):
        if not self.session or self.phase == Phase.RETRY:
            return self.phase.value
        labels = [self.phase.value]
        if not self.loaded:
            labels.append(Phase.LOADING.value)
        elif self.processing:
            labels.append("Processing speech")
        seconds = int(self.queue.seconds)
        if seconds >= 2:
            labels.append(f"{seconds}s queued")
        return " · ".join(labels)

    def set_phase(self, state):
        self.phase = state
        self.changed.emit()

    def switch(self, key):
        if self.session or self.switching or available_model(key) != Phase.READY:
            return False
        self.unload()
        self.opts = dict(self.prefs.speech(), model=key)
        self.switching = True
        self.set_phase(Phase.LOADING)
        self.launch()
        return True

    def start(self, key):
        if self.session or self.switching:
            return
        state = available_model(self.prefs.speech()["model"])
        if state != Phase.READY:
            self.set_phase(state)
            self.notice.emit(
                "Check the runtime and install or validate models in Speech Recognition."
            )
            return
        if not self.rec.devices.get(key):
            self.notice.emit("Select an available microphone before dictating.")
            return
        opts = self.prefs.speech()
        if self.opts != opts:
            self.unload()
        self.queue = Backlog(self.rec.trace)
        self.rec.start(key, replace=True, sink=self.queue.append)
        if self.rec.state != State.RECORDING or self.rec.take.sink != self.queue.append:
            self.queue = None
            return
        self.begin(opts)

    def begin(self, opts):
        self.phrases.reset()
        self.session_profile = self.profile_override or self.prefs.get("profile")
        self.policy = selected(self.prefs, self.session_profile)
        self.started.emit()
        self.session = uuid4().hex
        self.journal = Journal()
        self.restarting = self.retried = False
        self.next_id = self.pending = self.depth = 0
        self.anchor = self.edit.textCursor()
        self.anchor.clearSelection()
        self.warned = False
        self.opts = opts
        self.set_phase(Phase.LISTENING)
        self.timer.start()
        if self.process is None:
            self.launch()

    def launch(self):
        self.watch.setInterval(models.CATALOG[self.opts["model"]].timeout_ms)
        proc = self.process = QProcess(self)
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.readyReadStandardOutput.connect(self.receive)
        proc.finished.connect(self.exited)
        proc.errorOccurred.connect(self.exited)
        proc.start(sys.executable, ["-I", "-m", "stt.recognition.worker"])
        proc.write(
            json.dumps([str(models.path_for(self.opts["model"])), self.opts]).encode() + b"\n"
        )
        self.watch.start()

    def exited(self, *args):
        if self.sender() is self.process:
            self.failure()

    def capture_changed(self):
        if not self.session:
            return
        if self.rec.state == State.PAUSED:
            self.queue.append(None)
            self.pending += 1
            self.set_phase(Phase.PAUSED)
        elif self.rec.state == State.RECORDING:
            self.set_phase(Phase.LISTENING)

    def problem(self, message):
        if (
            self.session
            and self.phase == Phase.PAUSED
            and message.startswith(("Input changed", "Microphone interrupted"))
        ):
            self.set_phase(Phase.DISCONNECTED)

    def stop(self):
        if self.phase == Phase.RETRY:
            self.retry()
        elif self.session:
            self.rec.pause()
            self.set_phase(Phase.FINISHING)
            if not self.pending:
                self.complete()

    def pump(self):
        if not self.session:
            return
        seconds = self.queue.seconds
        if seconds >= 120 and not self.warned:
            self.warned = True
            self.notice.emit("Recognition is behind. Capture will pause at four minutes queued.")
        if seconds >= 240 and self.rec.state == State.RECORDING:
            self.rec.pause()
            self.notice.emit("Paused to protect queued speech. Resume when processing catches up.")
        if seconds < 60:
            self.warned = False
        if int(seconds) != self.depth and max(seconds, self.depth) >= 2:
            self.changed.emit()
        self.depth = int(seconds)
        if self.loaded and not self.busy:
            j = self.journal
            restart = []
            if self.restarting:
                block, final = bytes(j.audio), j.final
                restart = [self.next_id, j.state]
                self.restarting = False
            else:
                if len(j.audio) > (self.opts["maximum"] + 1) * 64000:
                    self.failure()
                    return
                item = self.queue.pop()
                if not item:
                    return
                block, final = item
                j.sent(block, final)
            header = json.dumps([self.session, len(block), final, *restart]).encode() + b"\n"
            self.sent_at = perf_counter()
            self.busy = True
            self.watch.start()
            if self.process.write(header + block) < 0:
                self.failure()

    def receive(self):
        proc = self.sender()
        while proc and proc is self.process and proc.canReadLine():
            try:
                msg = json.loads(bytes(proc.readLine()))
                if msg["kind"] in ("result", "ack") and "checkpoint" not in msg:
                    raise ValueError("Missing worker checkpoint")
                self.message(msg)
            except (KeyError, ValueError, TypeError):
                self.failure()

    def message(self, msg):
        kind = msg["kind"]
        if kind == "error":
            self.failure()
        elif kind == "ready":
            if msg.get("model") and msg["model"] != self.opts["model"]:
                self.failure()
                return
            self.loaded = True
            self.runtime_version = msg.get("version")
            self.load_seconds = msg["seconds"]
            if self.opts:
                self.measurements[self.opts["model"]] = f"Last load {self.load_seconds:.2f} s"
            self.watch.stop()
            if self.switching:
                self.switching = False
                self.prefs.set("model", self.opts["model"])
                self.prefs.sync()
                self.phase = Phase.READY
                self.switched.emit(True)
            self.changed.emit()
            self.pump()
        elif self.session and msg["session"] == self.session:
            if kind == "processing":
                self.processing = True
                self.changed.emit()
            elif kind == "result":
                if msg["segment"] < self.next_id:
                    return
                if msg["segment"] != self.next_id:
                    self.failure()
                    return
                if "checkpoint" in msg:
                    self.journal.validate(msg["checkpoint"])
                if not isinstance(msg["text"], str):
                    raise ValueError
                if "delivered_at" in msg:
                    msg["delivery"] = perf_counter() - msg["delivered_at"]
                    msg["request_transport"] = msg["received_at"] - self.sent_at
                if "peak_mib" in msg and self.runtime_version:
                    self.measurements[self.opts["model"]] = (
                        f"Load {self.load_seconds:.2f} s · Last decode {msg['inference']:.2f} s · Peak {msg['peak_mib']:.0f} MiB"
                    )
                cursor = self.edit.textCursor()
                following = (
                    not cursor.hasSelection() and cursor.position() == self.anchor.position()
                )
                self.phrases.commit(msg)
                self.next_id += 1
                if following:
                    self.edit.ensureCursorVisible()
                if self.session and "checkpoint" in msg:
                    self.journal.advance(msg["checkpoint"])
                self.committed.emit(msg)
            elif kind == "ack":
                if "checkpoint" in msg:
                    if (
                        msg["next_id"] != self.next_id
                        or not self.busy
                        or msg["final"] != self.journal.final
                    ):
                        self.failure()
                        return
                    self.journal.advance(msg["checkpoint"])
                self.journal.final = False
                self.watch.stop()
                refresh = self.processing or self.depth >= 2 or msg["final"]
                self.busy = self.processing = False
                if msg["final"]:
                    self.pending -= 1
                    if not self.pending and self.phase == Phase.FINISHING:
                        self.complete()
                        return
                if self.rec.state == State.RECORDING:
                    state = Phase.SPEECH if msg["speech"] else Phase.LISTENING
                    if state != self.phase:
                        self.set_phase(state)
                if refresh:
                    self.changed.emit()
                self.pump()

    def complete(self, state=Phase.STOPPED):
        self.timer.stop()
        self.session = None
        self.journal = None
        self.anchor = None
        self.queue = None
        self.release_take()
        if state != Phase.STOPPED or not self.prefs.get("keep"):
            self.unload()
        self.set_phase(state)
        self.finished.emit()
        if state == Phase.STOPPED:
            self.set_phase(Phase.READY)

    def release_take(self):
        self.rec.discard()

    def failure(self):
        switching = self.switching
        self.unload()
        if switching:
            self.set_phase(Phase.ERROR)
            self.switched.emit(False)
            return
        if self.session:
            finishing = self.phase == Phase.FINISHING
            self.rec.pause()  # drain conversion before checking for outstanding audio
            if self.journal.audio or self.queue.seconds:
                self.finish_after_retry = finishing
                if not self.retried:
                    self.retried = True
                    self.notice.emit("Worker stopped. Recovering speech. Capture paused.")
                    self.retry()
                else:
                    self.timer.stop()
                    self.set_phase(Phase.RETRY)
                    self.notice.emit("Speech held in memory. Retry with F9 or discard with Esc.")
                return
            self.complete(Phase.ERROR)
        else:
            self.set_phase(Phase.ERROR)
        self.notice.emit("Recognition failed. Validate models and restart dictation.")

    def retry(self):
        if self.session and self.process is None:
            self.restarting = True
            self.set_phase(Phase.FINISHING if self.finish_after_retry else Phase.PAUSED)
            self.timer.start()
            self.launch()

    def cancel(self):
        if self.session:
            self.unload()
            self.complete()
            self.notice.emit("Cancelled uncommitted speech. Inserted text kept.")

    def unload(self):
        self.switching = False
        proc, self.process = self.process, None
        self.watch.stop()
        self.loaded = self.busy = self.processing = False
        if proc:
            proc.closeWriteChannel()
            if proc.state() != QProcess.ProcessState.NotRunning:
                proc.kill()
            proc.waitForFinished(1500)
            proc.deleteLater()
