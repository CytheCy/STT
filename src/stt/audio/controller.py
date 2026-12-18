import logging
from enum import StrEnum

from PySide6.QtCore import QObject, QTimer, Signal

from . import backend
from .devices import identity
from .session import Segment, Take


class State(StrEnum):
    IDLE = "Ready"
    RECORDING = "Recording"
    PAUSED = "Paused"
    STOPPED = "Recorded"
    PLAYING = "Playing"


class Recorder(QObject):
    changed = Signal()
    progress = Signal()
    problem = Signal(str)

    def __init__(self, devices, driver=backend):
        super().__init__()
        self.devices = devices
        self.driver = driver
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.tick)
        self.state = State.IDLE
        self.trace = None
        self.spool = False
        self.take = self.endpoint = self.segment = None
        self.active = ""
        self.input_key = self.output_key = ""
        devices.changed.connect(self.devices_changed)

    @property
    def unsaved(self):
        return self.take and not self.take.sink and self.take.stats.frames and not self.take.saved

    def transition(self, state):
        self.state = state
        if state in (State.RECORDING, State.PLAYING):
            self.timer.start()
        else:
            self.timer.stop()
        self.changed.emit()

    def start(self, key, replace=False, sink=None):
        if self.state not in (State.IDLE, State.PAUSED, State.STOPPED):
            return
        if self.unsaved and self.state == State.STOPPED and not replace:
            self.problem.emit("Save or discard the recording first.")
            return
        old = self.take
        fresh = self.state != State.PAUSED
        try:
            device = self.devices.get(key)
            self.endpoint = self.driver.Input(device)
            self.take = Take(sink, spool=self.spool, trace=self.trace) if fresh else old
            self.segment = Segment(self.take, self.endpoint.format)
            self.endpoint.start(self.segment)
            self.active = identity(device)
            self.input_key = key
        except Exception as exc:
            logging.warning("STT audio initialization failed (%s)", type(exc).__name__)
            self._release()
            if fresh and self.take is not old:
                self.take.close()
                self.take = old
            self.problem.emit(str(exc))
            return
        if fresh and old:
            old.close()
        self.transition(State.RECORDING)

    def _release(self):
        self.timer.stop()
        endpoint, self.endpoint = self.endpoint, None
        if endpoint:
            try:
                endpoint.stop()
            except (OSError, RuntimeError) as exc:
                logging.warning("STT could not release audio endpoint (%s)", type(exc).__name__)
                self.problem.emit("Audio endpoint closed unexpectedly. Check the recording.")
        if self.segment:
            self.segment.finish()
            self.segment = None
        self.active = ""

    def pause(self):
        if self.state == State.RECORDING:
            self._release()
            self.transition(State.PAUSED)
            if self.take.error:
                self.problem.emit(self.take.error)

    def stop(self):
        if self.state == State.RECORDING:
            self.pause()
        if self.state in (State.PAUSED, State.PLAYING):
            self._release()
            if self.take.stats.frames:
                self.transition(State.STOPPED)
            else:
                self.discard()

    def play(self, key):
        if self.state != State.STOPPED:
            return
        try:
            device = self.devices.get(key, True)
            self.endpoint = self.driver.Output(device)
            self.endpoint.start(self.take)
            self.output_key = key
            self.active = identity(device)
        except Exception as exc:
            logging.warning("STT audio initialization failed (%s)", type(exc).__name__)
            self._release()
            self.problem.emit(str(exc))
            return
        self.transition(State.PLAYING)

    def devices_changed(self):
        if self.state == State.RECORDING:
            if identity(self.devices.get(self.input_key)) != self.active:
                self.pause()
                self.problem.emit("Input changed. Reconnect or choose a microphone, then resume.")
        elif self.state == State.PLAYING:
            if identity(self.devices.get(self.output_key, True)) != self.active:
                self.stop()
                self.problem.emit("Output changed. Playback stopped.")

    def tick(self):
        try:
            if self.state == State.PLAYING:
                if self.endpoint.pump():
                    self.stop()
            elif self.state == State.RECORDING:
                self.endpoint.check()
                if self.take.error:
                    self.pause()
                else:
                    self.progress.emit()
        except Exception as exc:
            logging.warning("STT audio interrupted (%s)", type(exc).__name__)
            if self.state == State.RECORDING:
                self.pause()
            else:
                self.stop()
            self.problem.emit(str(exc))

    def discard(self):
        self._release()
        if self.take:
            self.take.close()
            self.take = None
        self.transition(State.IDLE)
