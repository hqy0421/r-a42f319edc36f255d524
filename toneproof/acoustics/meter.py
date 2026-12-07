"""Analyze the exact digitally rendered steady-state recording for one seat and revision."""

from array import array
from io import BytesIO
import math
import sys
import wave

from toneproof.acoustics import pcm16, phasor
from toneproof.measurement import Invalid, integer


def read_mono(data, sample_rate):
    try:
        with wave.open(BytesIO(data), "rb") as source:
            if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (sample_rate, 1, 2):
                raise Invalid("listening sample format differs from this measurement")
            frames = source.getnframes()
            values = array("h")
            values.frombytes(source.readframes(frames))
            if sys.byteorder != "little":
                values.byteswap()
    except (EOFError, wave.Error) as error:
        raise Invalid("invalid listening sample") from error
    if len(values) != frames:
        raise Invalid("incomplete listening sample")
    return values


def levels(frames):
    if not frames:
        return {"peak": 0.0, "rms": 0.0, "ceiling": 0, "dc": 0.0}
    scale = 32768
    length = len(frames)
    return {
        "peak": max(abs(value) for value in frames) / scale,
        "rms": math.sqrt(sum(value * value for value in frames) / length) / scale,
        "ceiling": sum(value in (-32768, 32767) for value in frames),
        "dc": sum(frames) / length / scale,
    }


def estimate_headroom(session, rows):
    rate = session["rate"]
    result = []
    for signal, source in rows.items():
        for settings, coefficient in zip(session["probes"], source, strict=True):
            hz = settings["hz"]
            sample_count = settings["cycles"] * rate // hz
            repeat = rate // math.gcd(hz, rate)
            raw = [settings["level"] * (phasor(hz, -frame, rate) * coefficient).imag
                   for frame in range(min(repeat, sample_count))]
            peak = max(abs(val) for val in raw)
            quantized = [pcm16(value) for value in raw]
            period = levels(quantized)
            clipped = sum(value > 1.0 or value < -32768 / 32767 for value in raw)
            result.append({
                "signal": signal, "hz": hz, "requested_peak": peak,
                "clip_frames": clipped * sample_count // len(raw), "rms": period["rms"],
            })
    return result


def envelope_window(values, lower, upper, bins):
    count = upper - lower
    if count <= 0:
        return []
    columns = []
    actual = min(count, bins)
    for column in range(actual):
        start = lower + column * count // actual
        end = lower + (column + 1) * count // actual
        frames = values[start:end]
        columns.append({"from": start, "to": end, "min": min(frames) / 32768, "max": max(frames) / 32768})
    return columns


def frames_by_frequency(session):
    lower = 0
    starts = []
    rate = session["rate"]
    for row in session["probes"]:
        span = row["cycles"] * rate // row["hz"]
        starts.append((row["hz"], lower, lower + span))
        lower += span
    return starts


def listen_meter(session, wav_data, bins, frequency=None):
    columns = integer(bins, 24, 420, "number of envelope columns")
    rate = session["rate"]
    samples = read_mono(wav_data, rate)
    segments = frames_by_frequency(session)
    lower, upper = 0, len(samples)
    if frequency is not None:
        found = next((row for row in segments if row[0] == frequency), None)
        if found is None:
            raise Invalid("probe frequency is absent in this session")
        _, lower, upper = found
    return {
        "rate": rate, "frames": len(samples), "from": lower, "to": upper,
        "columns": envelope_window(samples, lower, upper, columns),
        "stats": levels(samples[lower:upper]),
        "probes": [{"hz": hz, "start": a, "end": b, **levels(samples[a:b])} for hz, a, b in segments],
    }
