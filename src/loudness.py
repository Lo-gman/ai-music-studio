"""
AI Music Studio - Loudness measurement and mastering.

Peak normalisation ("make it as loud as 0.7") says nothing about perceived
loudness, so tracks ended up at wildly different volumes and YouTube's own
normalisation then treated them inconsistently. This module measures EBU R128
integrated loudness with ffmpeg's `loudnorm` meter and masters to a target
(YouTube's reference is about -14 LUFS).

If ffmpeg is unavailable it falls back to RMS-based matching so the pipeline
still runs without a hard dependency.
"""

import json
import math
import os
import re
import shutil
import subprocess

import numpy as np

TARGET_LUFS = -14.0
CEILING_DB = -1.0
SR = 44100


def ffmpeg_path():
    return shutil.which("ffmpeg")


def db_to_gain(db):
    return 10.0 ** (db / 20.0)


def gain_to_db(gain):
    return 20.0 * math.log10(max(gain, 1e-12))


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def measure_loudness(path):
    """Return {'input_i','input_tp','input_lra'} for a file, or None."""
    exe = ffmpeg_path()
    if not exe:
        return None
    cmd = [
        exe, "-hide_banner", "-nostats", "-i", path,
        "-af", f"loudnorm=I={TARGET_LUFS}:TP=-1:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              errors="ignore", timeout=1800)
    except (OSError, subprocess.SubprocessError):
        return None
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    if not blocks:
        return None
    try:
        data = json.loads(blocks[-1])
    except json.JSONDecodeError:
        return None
    out = {k: _as_float(data.get(k))
           for k in ("input_i", "input_tp", "input_lra", "input_thresh")}
    return out


def _read_wav_mono_stereo(path):
    import wave
    with wave.open(path, "rb") as w:
        channels = w.getnchannels()
        width = w.getsampwidth()
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise RuntimeError("fallback mastering expects 16-bit PCM")
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels)
    return audio, rate


def _write_wav(path, audio, rate):
    import wave
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2 if pcm.ndim == 2 else 1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def master_file(raw_path, out_path, target_lufs=TARGET_LUFS, ceiling_db=CEILING_DB):
    """Master `raw_path` to `out_path` at a target integrated loudness.

    Returns a dict describing what was done, for the provenance record.
    """
    info = measure_loudness(raw_path)
    exe = ffmpeg_path()

    if info and info.get("input_i") is not None and exe:
        gain_db = target_lufs - info["input_i"]
        ceiling = db_to_gain(ceiling_db)
        # Trim the gain a little when it would simply be undone by the limiter
        if info.get("input_tp") is not None:
            max_gain = (ceiling_db - info["input_tp"])
            if gain_db > max_gain + 6.0:
                gain_db = max_gain + 6.0
        af = (
            f"volume={gain_db:.2f}dB,"
            f"alimiter=limit={ceiling:.4f}:attack=5:release=50:level=false"
        )
        cmd = [
            exe, "-y", "-hide_banner", "-loglevel", "error",
            "-i", raw_path, "-af", af, "-ar", str(SR), "-ac", "2",
            "-c:a", "pcm_s16le", out_path,
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        after = measure_loudness(out_path) or {}
        return {
            "mode": "ebur128",
            "target_lufs": target_lufs,
            "measured_lufs": info.get("input_i"),
            "measured_true_peak": info.get("input_tp"),
            "gain_db": round(gain_db, 2),
            "final_lufs": after.get("input_i"),
            "ceiling_db": ceiling_db,
        }

    # --- fallback: no ffmpeg, or unmeasurable input -------------------------
    audio, rate = _read_wav_mono_stereo(raw_path)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    current_rms = float(np.sqrt(np.mean(audio ** 2))) if audio.size else 0.0
    # A crude LUFS stand-in: RMS with a +3 dB loudness offset, then peak-safe.
    approx_lufs = gain_to_db(max(current_rms, 1e-9)) + 3.0
    gain_db = target_lufs - approx_lufs
    audio = audio * db_to_gain(gain_db)
    ceiling = db_to_gain(ceiling_db)
    if peak > 0:
        audio = np.clip(audio, -ceiling, ceiling)
    _write_wav(out_path, audio, rate)
    return {
        "mode": "rms_fallback",
        "target_lufs": target_lufs,
        "measured_lufs": round(approx_lufs, 2),
        "measured_true_peak": round(gain_to_db(peak), 2) if peak else None,
        "gain_db": round(gain_db, 2),
        "final_lufs": None,
        "ceiling_db": ceiling_db,
    }


def encode_mp3(wav_path, mp3_path, quality=2):
    """Transcode WAV -> MP3 with libmp3lame (VBR ~190 kbps)."""
    exe = ffmpeg_path()
    if not exe:
        return False
    try:
        subprocess.run(
            [exe, "-y", "-hide_banner", "-loglevel", "error",
             "-i", wav_path, "-codec:a", "libmp3lame",
             "-qscale:a", str(quality), mp3_path],
            check=True, capture_output=True,
        )
        return True
    except (subprocess.CalledProcessError, OSError):
        return False


def cleanup(*paths):
    for p in paths:
        try:
            if p and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass
