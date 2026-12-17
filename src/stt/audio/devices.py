import json

from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QAudioFormat, QMediaDevices

from .pcm import TYPES, Format


def identity(device):
    return bytes(device.id()).hex() if device and not device.isNull() else ""


def preference(device, unique=True):
    return json.dumps([identity(device), device.description(), unique]) if identity(device) else ""


def stored_device(key):
    try:
        uid, name, unique = json.loads(key)
        if isinstance(uid, str) and isinstance(name, str) and isinstance(unique, bool):
            return uid, name, unique
    except (TypeError, ValueError):
        pass
    return "", "Unknown device", False


def resolve(devices, default, key):
    if not key:
        return next((d for d in devices if identity(d) == identity(default)), None)
    uid, name, unique = stored_device(key)
    for device in devices:
        if identity(device) == uid:
            return device
    matches = [d for d in devices if d.description() == name]
    return matches[0] if unique and len(matches) == 1 else None


def negotiate(device):
    if not identity(device):
        raise ValueError("Device unavailable. Select another device or reconnect it.")
    preferred = device.preferredFormat()
    for kind in [preferred.sampleFormat(), *device.supportedSampleFormats()]:
        fmt = QAudioFormat(preferred)
        fmt.setSampleFormat(kind)
        if kind.name in TYPES and fmt.isValid() and device.isFormatSupported(fmt):
            return fmt, Format(fmt.sampleRate(), fmt.channelCount(), kind.name)
    raise ValueError("No supported PCM format. Check the device profile in System Settings.")


class Devices(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.media = QMediaDevices(self)
        self.media.audioInputsChanged.connect(self.changed)
        self.media.audioOutputsChanged.connect(self.changed)

    def devices(self, output=False):
        if output:
            return self.media.audioOutputs(), self.media.defaultAudioOutput()
        return self.media.audioInputs(), self.media.defaultAudioInput()

    def get(self, key, output=False):
        return resolve(*self.devices(output), key)
