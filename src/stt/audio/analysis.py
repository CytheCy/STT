import math
from dataclasses import dataclass

import numpy as np


def db(value):
    return 20 * math.log10(max(1e-6, value))


@dataclass
class Stats:
    frames: int = 0
    power: float = 0
    peak: float = 0
    clipped: bool = False
    active: int = 0

    def add(self, samples, peak, clipped):
        self.peak = max(self.peak, peak)
        self.clipped |= clipped
        self.frames += len(samples)
        energy = float(np.sum(samples * samples, dtype="d"))
        self.power += energy
        if energy > 1e-5 * len(samples):
            self.active += len(samples)

    @property
    def rms(self):
        return db(math.sqrt(self.power / max(self.frames, 1)))

    def advice(self):
        if self.clipped:
            return "Clipping detected. Reduce the system input volume."
        if self.rms < -40:
            return "Very quiet. Move closer or increase the system input volume."
        if db(self.peak) > -2:
            return "High peaks. Lower the system input volume slightly."
        return "No clipping detected."


def calibration(noise, speech, passage):
    from .pcm import RATE

    voice = Stats(
        speech.frames + passage.frames,
        speech.power + passage.power,
        max(speech.peak, passage.peak),
        speech.clipped or passage.clipped,
    )
    snr = voice.rms - noise.rms
    clipped = noise.clipped or voice.clipped
    summary = (
        f"Background {noise.rms:.1f} dBFS   •   Speech {voice.rms:.1f} dBFS\n"
        f"Peak {db(voice.peak):.1f} dBFS   •   Clipping {'yes' if clipped else 'no'}"
    )
    if (
        noise.frames < 4.8 * RATE
        or speech.frames < 9.8 * RATE
        or speech.active < 2 * RATE
        or passage.active < RATE
        or min(speech.rms, passage.rms) - noise.rms < 6
        or noise.power == 0
        or clipped
    ):
        return summary + "\nUnreliable measurement. " + (
            "Lower input volume and retry."
            if clipped
            else "Check microphone, reduce background noise and repeat all steps."
        ), False
    return summary + f"\nApprox. SNR {snr:.1f} dB. " + (
        "Try a quieter room." if snr < 15 else voice.advice()
    ), True
