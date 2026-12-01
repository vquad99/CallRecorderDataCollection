"""Audio files: browser original, delivery file, inspection, measurements.

AUDIO-019..022: a deterministic pipeline. The original (32-bit float, every channel the browser
delivered, interleaved) is never changed. Face-to-face (D-123): the browser records at the
project's rate (16 kHz) and the delivery file is the recording itself: the first channel (D-041),
its samples stored as signed 16-bit by rounding to nearest and clipping, with no resampling, no
dither, no gain, no filtering, no channel mixing. Telephony (D-101): every channel of the
provider's file is kept, with the same rounding and clipping; a file already at 16 kHz is copied
sample for sample (D-134), any other rate is resampled with libsoxr "VHQ" (the resampler FFmpeg
uses for `aresample=resampler=soxr`) to 16 kHz. Every step is recorded by the caller.
"""

from __future__ import annotations

import hashlib
import struct
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soxr

TARGET_RATE = 16_000
BLOCK = 1 << 20
SILENCE_DBFS = -50.0
FRAME_SECONDS = 0.02
# The two sample formats this platform writes: browser originals and delivery files.
MEASURABLE_CODECS = ("pcm_s16le", "pcm_f32le")
SOXR_VERSION = getattr(soxr, "__version__", "unknown")

# Effective speech and pauses (D-148), measured on the same 20 ms windows as the silence. Every
# number the measurement uses is here.
# - A window is speech when any channel is at SPEECH_DBFS or louder (the silence threshold): a phone
#   call keeps one speaker per channel, so either side talking counts, and both at once count once.
# - A quiet gap shorter than SPEECH_BRIDGE_MS between speech is part of the speech: the breaks
#   between syllables and words are not silence.
# - A sound shorter than SPEECH_MIN_MS on its own (after the gaps are bridged) is a click or a tap,
#   not speech.
# - A pause is a silent stretch between the first and the last speech; silence before the first
#   word and after the last is not a pause. The pauses of PAUSE_KEEP_MS or longer are kept with the
#   file (the shortest limit a project may set), so a changed limit needs no new measurement.
# Measured by level only: a background noise as loud as speech counts as speech; the QC
# Executive's ear stays the judge of noise.
SPEECH_DBFS = SILENCE_DBFS
SPEECH_BRIDGE_MS = 300
SPEECH_MIN_MS = 100
PAUSE_KEEP_MS = 1000


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for part in iter(lambda: handle.read(BLOCK), b""):
            digest.update(part)
    return digest.hexdigest()


def channel_handling(channels: int) -> str:
    """How the derived mono file is made from the original (D-041)."""
    return "mono" if channels == 1 else f"first channel of {channels}"


# The step that makes a face-to-face delivery file (AUDIO-017): no resampler is involved.
DELIVERY_TOOL = ("ccp float32 to int16", "1")


def delivery_parameters(channels: int, rate: int) -> str:
    """How a face-to-face delivery file was made, in plain words (D-123)."""
    kept = "mono input" if channels == 1 else f"channel 1 of {channels} kept, others not mixed in"
    return (
        f"{kept}; recorded at {rate} Hz; samples kept as recorded, stored as 16-bit "
        "(float32 -> int16 round-half-even, clip, no dither); no resampling"
    )


def to_pcm16(samples: np.ndarray) -> np.ndarray:
    """float32 in [-1, 1) to signed 16-bit: round half to even, clip, no dither."""
    return np.clip(np.round(samples.astype(np.float64) * 32768.0), -32768, 32767).astype("<i2")


def float_wav_header(frames: int, rate: int, channels: int) -> bytes:
    block_align = 4 * channels
    data_bytes = frames * block_align
    # WAVE_FORMAT_IEEE_FLOAT, interleaved channels
    fmt = struct.pack("<HHIIHH", 3, channels, rate, rate * block_align, block_align, 32)
    fact = struct.pack("<I", frames)
    return (
        b"RIFF"
        + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(fact) + 8 + data_bytes)
        + b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"fact"
        + struct.pack("<I", len(fact))
        + fact
        + b"data"
        + struct.pack("<I", data_bytes)
    )


def write_float_wav(raw: Path, out: Path, rate: int, channels: int = 1) -> None:
    """Wrap raw little-endian float32 samples (interleaved when channels > 1) in a WAV container
    without changing a single byte of them."""
    size = raw.stat().st_size
    if channels < 1 or size % (4 * channels):
        raise ValueError("raw float32 data is not a whole number of frames")
    with out.open("wb") as dst, raw.open("rb") as src:
        dst.write(float_wav_header(size // (4 * channels), rate, channels))
        for part in iter(lambda: src.read(BLOCK), b""):
            dst.write(part)


def pcm16_delivery(
    raw: Path,
    rate: int,
    out: Path,
    channels: int = 1,
    *,
    offset: int = 0,
    length: int | None = None,
) -> None:
    """Face-to-face delivery file (D-123): the first channel of the interleaved float32 input,
    at the rate it was recorded, as signed 16-bit. Nothing else changes: no resampling.

    Reads `length` bytes from `offset` (a WAV file's data chunk can be read in place, without a
    second copy), one block at a time, so memory use does not grow with the recording's length.
    """
    length = raw.stat().st_size - offset if length is None else length
    if channels < 1 or length % (4 * channels):
        raise ValueError("raw float32 data is not a whole number of frames")
    block_bytes = BLOCK * 4 * channels  # whole frames per read
    remaining = length
    with raw.open("rb") as src, wave.open(str(out), "wb") as dst:
        src.seek(offset)
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        while remaining > 0:
            part = src.read(min(block_bytes, remaining))
            if not part:
                break
            remaining -= len(part)
            samples = np.frombuffer(part, dtype="<f4")[::channels]
            dst.writeframes(to_pcm16(samples).tobytes())


def telephony_delivery_tool(rate: int) -> tuple[str, str, str]:
    """(tool, version, conversion) for a phone call's delivery file made from a provider file at
    `rate`, as resample_keep_channels_to_pcm16 makes it."""
    if rate == TARGET_RATE:
        return (
            f"libsndfile decode + {DELIVERY_TOOL[0]}",
            DELIVERY_TOOL[1],
            f"{TARGET_RATE} Hz as delivered, no resampling",
        )
    return (
        "libsndfile decode + python-soxr",
        SOXR_VERSION,
        f"libsoxr quality=VHQ, {rate} Hz -> {TARGET_RATE} Hz",
    )


def resample_keep_channels_to_pcm16(
    raw: Path, rate: int, out: Path, channels: int, *, offset: int = 0, length: int | None = None
) -> None:
    """Telephony delivery file (D-101): every channel of the interleaved float32 input, 16 kHz,
    signed 16-bit; channels are kept apart, never mixed. Input already at 16 kHz is copied sample
    for sample (D-134); any other rate goes through the resampler. Same rounding and clipping as
    the face-to-face file, one block at a time."""
    length = raw.stat().st_size - offset if length is None else length
    if channels < 1 or length % (4 * channels):
        raise ValueError("raw float32 data is not a whole number of frames")
    stream = (
        None
        if rate == TARGET_RATE
        else soxr.ResampleStream(rate, TARGET_RATE, channels, dtype="float32", quality="VHQ")
    )
    block_bytes = BLOCK * 4 * channels
    remaining = length
    with raw.open("rb") as src, wave.open(str(out), "wb") as dst:
        src.seek(offset)
        dst.setnchannels(channels)
        dst.setsampwidth(2)
        dst.setframerate(TARGET_RATE)
        while True:
            part = src.read(min(block_bytes, remaining))
            remaining -= len(part)
            last = remaining <= 0 or len(part) == 0
            frames = np.frombuffer(part, dtype="<f4").reshape(-1, channels)
            if stream is not None:
                frames = stream.resample_chunk(frames, last=last)
            dst.writeframes(np.ascontiguousarray(to_pcm16(frames)).tobytes())
            if last:
                break


@dataclass(frozen=True)
class ProviderAudio:
    """What a provider's file turned out to be, as read by libsndfile."""

    container: str
    codec: str
    sample_rate: int
    channels: int
    bit_depth: int


# A phone recording has one or two channels at a telephone or studio rate: anything far outside
# that is refused before it is decoded (D-163).
MAX_DECODE_CHANNELS = 8
MAX_DECODE_RATE = 192_000

_SUBTYPE_BITS = {
    "PCM_S8": 8,
    "PCM_U8": 8,
    "PCM_16": 16,
    "PCM_24": 24,
    "PCM_32": 32,
    "FLOAT": 32,
    "DOUBLE": 64,
    "ULAW": 8,
    "ALAW": 8,
}


def decode_to_float_wav(src: Path, out: Path, max_seconds: int | None = None) -> ProviderAudio:
    """Decode any file libsndfile reads (WAV incl. mu-law/A-law, MP3, FLAC, Ogg) to a 32-bit float
    WAV at its own rate with all its channels. The samples are decoded, not changed: no
    resampling, gain or mixing. Raises ValueError for a format it cannot read, or for audio
    longer than `max_seconds` or with an unlikely rate or channel count: a small compressed file
    must not unpack into gigabytes on the worker's disk (D-163)."""
    import soundfile

    try:
        handle = soundfile.SoundFile(str(src))
    except (RuntimeError, soundfile.LibsndfileError):
        # The library's own message names a path on this server; people get the reason only.
        raise ValueError(
            "The provider's file is not audio this platform can read (WAV, MP3, FLAC or Ogg): "
            "the format is not supported or the file is damaged"
        ) from None
    raw = out.with_suffix(".f32")
    with handle, raw.open("wb") as dst:
        rate, channels = int(handle.samplerate), int(handle.channels)
        info = ProviderAudio(
            container=str(handle.format).lower(),
            codec=str(handle.subtype).lower(),
            sample_rate=rate,
            channels=channels,
            bit_depth=_SUBTYPE_BITS.get(str(handle.subtype), 0),
        )
        if not (1 <= channels <= MAX_DECODE_CHANNELS and 1 <= rate <= MAX_DECODE_RATE):
            raise ValueError(
                f"The provider's file has {channels} channel(s) at {rate} Hz, which is not a "
                "phone recording"
            )
        limit = max_seconds * rate if max_seconds else None
        too_long = ValueError(f"The provider's recording is longer than {max_seconds} seconds")
        if limit is not None and handle.frames > limit:
            raise too_long
        written = 0
        for block in handle.blocks(blocksize=1 << 16, dtype="float32", always_2d=True):
            written += len(block)
            if limit is not None and written > limit:
                raise too_long  # the declared length can be wrong: the decoded one counts
            dst.write(np.ascontiguousarray(block, dtype="<f4").tobytes())
    try:
        write_float_wav(raw, out, rate, channels)
    finally:
        raw.unlink(missing_ok=True)
    return info


@dataclass(frozen=True)
class WavInfo:
    container: str
    codec: str
    sample_format: str
    sample_rate: int
    bit_depth: int
    channels: int
    duration_ms: int
    size_bytes: int
    data_offset: int
    data_bytes: int


def all_finite(data: bytes) -> bool:
    """True when raw float32 samples hold only real numbers (no NaN, no infinity)."""
    return bool(np.isfinite(np.frombuffer(data, dtype="<f4")).all())


def inspect_wav(path: Path) -> WavInfo:
    """Read the RIFF/WAVE structure directly (no decoding library involved).

    Every way a file can be damaged raises ValueError with a plain reason: cut off, inconsistent
    format fields, or a data chunk that is not a whole number of frames.
    """
    file_size = path.stat().st_size
    with path.open("rb") as handle:
        head = handle.read(12)
        if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            raise ValueError("not a RIFF/WAVE file")
        fmt: tuple[int, ...] | None = None
        while True:
            chunk = handle.read(8)
            if len(chunk) < 8:
                raise ValueError("WAV file has no data chunk")
            cid, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
            if cid == b"fmt ":
                raw = handle.read(16)
                if size < 16 or len(raw) < 16:
                    raise ValueError("WAV file is cut off inside its format header")
                fmt = struct.unpack("<HHIIHH", raw)
                handle.seek(size - 16 + (size % 2), 1)
            elif cid == b"data":
                if fmt is None:
                    raise ValueError("WAV data chunk before fmt chunk")
                tag, channels, rate, _byte_rate, block_align, bits = fmt
                if channels < 1 or rate < 1 or bits < 8 or block_align != channels * (bits // 8):
                    raise ValueError("WAV format fields are inconsistent")
                if size % block_align:
                    raise ValueError("WAV data is not a whole number of frames")
                if handle.tell() + size > file_size:
                    raise ValueError("WAV data is truncated")
                codec = {1: f"pcm_s{bits}le", 3: f"pcm_f{bits}le"}.get(tag, f"wav_format_{tag}")
                frames = size // block_align
                return WavInfo(
                    container="wav",
                    codec=codec,
                    sample_format="int" if tag == 1 else "float",
                    sample_rate=rate,
                    bit_depth=bits,
                    channels=channels,
                    duration_ms=round(frames * 1000 / rate) if rate else 0,
                    size_bytes=path.stat().st_size,
                    data_offset=handle.tell(),
                    data_bytes=size,
                )
            else:
                handle.seek(size + (size % 2), 1)


@dataclass(frozen=True)
class Speech:
    """Effective speech and the pauses inside it (D-148), in milliseconds."""

    effective_ms: int
    longest_pause_ms: int  # 0 when the speech has no pause
    pauses_ms: tuple[int, ...]  # every pause of PAUSE_KEEP_MS or longer, in order

    def long_pauses(self, limit_ms: int) -> int:
        """How many pauses are longer than `limit_ms` (at least PAUSE_KEEP_MS)."""
        return sum(1 for p in self.pauses_ms if p > limit_ms)


def _runs(flags: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(starts, lengths) of the runs of equal values in a boolean array."""
    if len(flags) == 0:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    starts = np.concatenate(([0], np.flatnonzero(np.diff(flags.astype(np.int8))) + 1))
    return starts, np.diff(np.concatenate((starts, [len(flags)])))


def speech_of(windows: np.ndarray, window_ms: float) -> Speech:
    """Effective speech from one flag per window (True: speech at SPEECH_DBFS or louder): short
    gaps inside speech bridged, lone short sounds dropped, pauses between the first and the last
    speech (the rules above SPEECH_DBFS)."""
    flags = np.array(windows, dtype=bool)
    starts, lengths = _runs(flags)
    for start, length in zip(starts, lengths, strict=True):
        inside = start > 0 and start + length < len(flags)
        if not flags[start] and inside and length * window_ms < SPEECH_BRIDGE_MS:
            flags[start : start + length] = True
    starts, lengths = _runs(flags)
    for start, length in zip(starts, lengths, strict=True):
        if flags[start] and length * window_ms < SPEECH_MIN_MS:
            flags[start : start + length] = False
    starts, lengths = _runs(flags)
    spoken = np.flatnonzero(flags)
    pauses: list[int] = []
    if len(spoken):
        first, last = spoken[0], spoken[-1]
        pauses = [
            round(length * window_ms)
            for start, length in zip(starts, lengths, strict=True)
            if not flags[start] and first < start < last
        ]
    return Speech(
        effective_ms=round(len(spoken) * window_ms),
        longest_pause_ms=max(pauses, default=0),
        pauses_ms=tuple(p for p in pauses if p >= PAUSE_KEEP_MS),
    )


@dataclass(frozen=True)
class Levels:
    peak_dbfs: float | None
    rms_dbfs: float | None
    clip_count: int
    clip_pct: float
    silence_pct: float
    # Loud speech minus the noise floor: 95th minus 10th percentile of the 20 ms window levels
    # (AQC-003). None for an empty file.
    dynamic_range_db: float | None = None
    # SHA-256 of the per-second level pattern (whole dB): the same conversation stored twice gives
    # the same value even when the files' bytes differ (AQC-007). None for an empty file.
    content_fingerprint: str | None = None
    # Effective speech and pauses (D-148). None where levels are not measured.
    speech: Speech | None = None


def _db(value: float) -> float | None:
    return round(20 * np.log10(value), 2) if value > 0 else None


def measure(path: Path) -> Levels:
    """Peak, RMS, clipping, silence, and effective speech with its pauses (D-148) over the whole
    file; read-only (AUDIO-018)."""
    info = inspect_wav(path)
    if info.codec not in MEASURABLE_CODECS:
        raise ValueError(f"levels cannot be measured for {info.codec}")
    dtype, scale, clip_at = (
        ("<i2", 32768.0, 32767) if info.codec == "pcm_s16le" else ("<f4", 1.0, 1.0)
    )
    data = np.memmap(
        path,
        dtype=dtype,
        mode="r",
        offset=info.data_offset,
        shape=(info.data_bytes // np.dtype(dtype).itemsize,),
    )
    # A 20 ms window spans every channel's samples for the same 20 ms (interleaved data).
    window = max(1, int(info.sample_rate * FRAME_SECONDS))
    frame = window * info.channels
    speech_level = 10 ** (SPEECH_DBFS / 20)
    peak = 0.0
    sum_sq = 0.0
    clips = 0
    silent = frames = 0
    window_levels: list[np.ndarray] = []
    speaking: list[np.ndarray] = []  # per window: some channel at the speech level (D-148)
    step = BLOCK - BLOCK % frame  # blocks hold whole windows, so no window is split
    for start in range(0, len(data), step):
        block = np.asarray(data[start : start + step], dtype=np.float64) / scale
        if not len(block):
            continue
        peak = max(peak, float(np.max(np.abs(block))))
        sum_sq += float(np.sum(block * block))
        clips += int(
            np.count_nonzero(
                np.abs(np.asarray(data[start : start + step], dtype=np.float64)) >= clip_at
            )
        )
        usable = len(block) - len(block) % frame
        if usable:
            rms = np.sqrt(np.mean(block[:usable].reshape(-1, frame) ** 2, axis=1))
            silent += int(np.count_nonzero(rms < 10 ** (SILENCE_DBFS / 20)))
            frames += len(rms)
            window_levels.append(20 * np.log10(np.maximum(rms, 1e-5)))  # floor -100 dBFS
            per_channel = np.sqrt(
                np.mean(block[:usable].reshape(-1, window, info.channels) ** 2, axis=1)
            )
            speaking.append(np.any(per_channel >= speech_level, axis=1))
    total = len(data)
    del data
    speech = speech_of(
        np.concatenate(speaking) if speaking else np.zeros(0, dtype=bool),
        1000 * window / info.sample_rate,
    )
    dynamic_range = fingerprint = None
    if window_levels:
        levels_db = np.concatenate(window_levels)
        low, high = np.percentile(levels_db, [10, 95])
        dynamic_range = round(float(high - low), 2)
        per_second = round(1 / FRAME_SECONDS)
        whole = len(levels_db) - len(levels_db) % per_second
        seconds = levels_db[:whole].reshape(-1, per_second).mean(axis=1) if whole else levels_db[:1]
        pattern = np.clip(np.round(seconds), -100, 0).astype(np.int8)
        fingerprint = hashlib.sha256(pattern.tobytes()).hexdigest()
    return Levels(
        peak_dbfs=_db(peak),
        rms_dbfs=_db(float(np.sqrt(sum_sq / total))) if total else None,
        clip_count=clips,
        clip_pct=round(100 * clips / total, 4) if total else 0.0,
        silence_pct=round(100 * silent / frames, 2) if frames else 100.0,
        dynamic_range_db=dynamic_range,
        content_fingerprint=fingerprint,
        speech=speech,
    )
