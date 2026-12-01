"""PCM helpers: WAV in/out and resampling. Pure functions over bytes.

Internal format everywhere behind the adapters: 16 kHz mono little-endian
PCM16 (stack.md §6). One format keeps VAD frame-aligned and the recording
mixable.
"""

from __future__ import annotations

import io
import wave

import numpy as np


def encode_wav(pcm16: bytes, sample_rate: int = 16_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(pcm16)
    return buffer.getvalue()


def decode_wav(data: bytes) -> tuple[bytes, int, int]:
    """Returns (pcm16 frames, sample_rate, channels). Rejects non-16-bit audio."""
    with wave.open(io.BytesIO(data)) as reader:
        if reader.getsampwidth() != 2:
            raise ValueError(f"expected 16-bit PCM, got {reader.getsampwidth() * 8}-bit")
        return reader.readframes(reader.getnframes()), reader.getframerate(), reader.getnchannels()


def resample_pcm16(pcm16: bytes, source_rate: int, target_rate: int, *, channels: int = 1) -> bytes:
    """Downmix to mono and resample with FFT band-limiting.

    FFT resampling (what scipy.signal.resample does) avoids the aliasing a
    plain linear interpolation adds when going 24 -> 16 kHz, without pulling
    SciPy into the image for one function.
    """
    samples = np.frombuffer(pcm16, dtype="<i2").astype(np.float32)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if source_rate == target_rate or samples.size == 0:
        return samples.astype("<i2").tobytes()
    target_len = round(samples.size * target_rate / source_rate)
    spectrum = np.fft.rfft(samples)
    keep = target_len // 2 + 1
    resized = np.zeros(keep, dtype=np.complex64)
    n = min(keep, spectrum.size)
    resized[:n] = spectrum[:n]
    out = np.fft.irfft(resized, n=target_len) * (target_len / samples.size)
    return bytes(np.clip(out, -32768, 32767).astype("<i2").tobytes())


def pcm_duration_ms(pcm16: bytes, sample_rate: int = 16_000) -> int:
    return int(len(pcm16) / 2 * 1000 / sample_rate)


def mix_timeline(segments: list[tuple[int, bytes]], sample_rate: int = 16_000) -> bytes:
    """Place (offset_ms, pcm16) segments on one timeline and sum them.

    Used by the recording finalizer. Offsets are milliseconds from session
    start (NFR-18), so a quote's start_ms stays a valid seek target in the mix.
    """
    if not segments:
        return b""
    end = max(offset * sample_rate // 1000 + len(pcm) // 2 for offset, pcm in segments)
    timeline = np.zeros(end, dtype=np.int32)
    for offset, pcm in segments:
        start = offset * sample_rate // 1000
        data = np.frombuffer(pcm, dtype="<i2").astype(np.int32)
        timeline[start : start + data.size] += data
    return np.clip(timeline, -32768, 32767).astype("<i2").tobytes()
