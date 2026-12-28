"""Royalty-free ambient cinematic music synthesizer tailored to ad mood."""

from __future__ import annotations

import asyncio
import math
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any, Dict, List

from app.providers.base import ProviderMeta

MOOD_CHORDS: Dict[str, List[List[float]]] = {
    "luxury": [
        [110.0, 164.81, 220.0, 261.63],   # Am
        [87.31, 130.81, 174.61, 220.0],   # Fmaj7
        [98.0, 146.83, 196.0, 246.94],    # G
        [82.41, 123.47, 164.81, 196.0],   # Em
    ],
    "energetic": [
        [130.81, 196.0, 261.63, 329.63],  # C
        [146.83, 220.0, 293.66, 349.23],  # Dm
        [110.0, 164.81, 220.0, 261.63],   # Am
        [98.0, 146.83, 196.0, 293.66],    # G
    ],
    "modern_tech": [
        [92.5, 138.59, 185.0, 220.0],     # F#m
        [110.0, 164.81, 220.0, 277.18],   # A
        [123.47, 185.0, 246.94, 293.66],  # Bm
        [82.41, 123.47, 164.81, 207.65],  # E
    ],
    "warm_story": [
        [130.81, 164.81, 196.0, 246.94],  # Cmaj7
        [110.0, 164.81, 196.0, 261.63],   # Am7
        [87.31, 130.81, 174.61, 220.0],   # Fmaj7
        [98.0, 146.83, 196.0, 246.94],    # G6
    ],
}


def _synthesize_ambient_wav(out_wav: Path, duration: float, mood: str) -> None:
    sr = 22050
    total_samples = int(sr * duration)
    chords = MOOD_CHORDS.get(mood, MOOD_CHORDS["luxury"])
    chord_len = max(3.5, duration / len(chords))
    pulse_hz = 2.0 if mood == "energetic" else (1.5 if mood == "modern_tech" else 0.5)

    frames = bytearray()
    for i in range(total_samples):
        t = i / sr
        c_idx = int(t / chord_len) % len(chords)
        local_t = t % chord_len
        fade = min(1.0, local_t / 0.8) * min(1.0, (chord_len - local_t) / 0.8)
        global_env = min(1.0, t / 1.2) * min(1.0, max(0.0, (duration - t) / 1.8))

        val = 0.0
        for f_idx, freq in enumerate(chords[c_idx]):
            weight = 0.34 if f_idx == 0 else (0.22 if f_idx == 1 else 0.14)
            # Gentle warm analog detune
            val += weight * math.sin(2.0 * math.pi * freq * t)
            val += (weight * 0.3) * math.sin(2.0 * math.pi * (freq * 1.004) * t)

        # Subtle rhythmic shimmer for energetic / modern tech moods
        pulse = 0.82 + 0.18 * math.sin(2.0 * math.pi * pulse_hz * t)
        sample = val * (0.55 + 0.45 * fade) * global_env * pulse * 0.24
        sample = max(-0.9, min(0.9, sample))
        frames += struct.pack("<h", int(sample * 32767))

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


async def run_library_synth(
    out_path: Path,
    duration: float,
    mood: str,
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    raw_wav = out_path.with_suffix(".wav")
    await asyncio.to_thread(_synthesize_ambient_wav, raw_wav, duration, mood)
    await asyncio.to_thread(
        subprocess.run,
        [
            "ffmpeg", "-y", "-i", str(raw_wav),
            "-af", "lowpass=f=1800,aecho=0.7:0.5:60:0.2",
            "-codec:a", "libmp3lame", "-b:a", "128k",
            str(out_path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    raw_wav.unlink(missing_ok=True)
    return {"path": str(out_path), "mood": mood, "duration": duration}


LIBRARY_SYNTH_META = ProviderMeta(
    id="library_synth",
    name="مؤلف مِشهد الموسيقي",
    stage="music",
    tier="local",
    description_ar="خلفية موسيقية سينمائية خالية من حقوق النشر تتكيّف مع مزاج الإعلان.",
    supports_arabic=True,
    requires_key=False,
    badge="خالية من الحقوق",
)

MUSIC_PROVIDERS = [(LIBRARY_SYNTH_META, run_library_synth)]
