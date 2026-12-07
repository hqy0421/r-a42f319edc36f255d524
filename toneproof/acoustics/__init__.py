"""Linear response and PCM primitives for synthetic sine probes."""

import cmath
from io import BytesIO
import math
from struct import Struct
import wave


def phasor(hz, at, rate):
    return cmath.exp(-1j * math.tau * ((hz * at) % rate) / rate)


def transfer(taps, hz, rate):
    return sum(tap["gain"] * phasor(hz, tap["at"], rate) for tap in taps)


def render_wav(rate, probes, coefficients, channels):
    """Render independent steady-state probes in order on a fixed PCM scale."""
    buffer = BytesIO()
    frames = bytearray()
    pcm_frame = Struct("<" + "h" * channels)
    for probe, row in zip(probes, coefficients, strict=True):
        hz, cycles, level = probe["hz"], probe["cycles"], probe["level"]
        for sample in range(cycles * rate // hz):
            oscillator = phasor(hz, -sample, rate)
            values = (pcm16(level * (oscillator * c).imag) for c in row)
            frames.extend(pcm_frame.pack(*values))
    with wave.open(buffer, "wb") as wav:
        wav.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(frames)
    return buffer.getvalue()


def pcm16(value):
    return max(-32768, min(32767, round(32767 * value)))
