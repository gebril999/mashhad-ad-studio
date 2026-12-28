"""Voiceover (TTS) providers: ElevenLabs, OpenAI TTS, Gemini TTS, Edge-TTS, and local fallback."""

from __future__ import annotations

import asyncio
import math
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any, Dict

import edge_tts
import httpx

from app.config import DEFAULT_VOICE_CONFIG, get_api_key
from app.providers.base import (
    ProviderError,
    ProviderMeta,
    ProviderUnavailableError,
    QuotaExceededError,
)


def probe_audio_duration(path: Path) -> float:
    """Measure exact audio duration in seconds using ffprobe."""
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        ).strip()
        return max(1.5, float(out))
    except Exception:
        return 4.5


def _handle_http_status(resp: httpx.Response, provider_name: str) -> None:
    if resp.status_code in (402, 429):
        raise QuotaExceededError(f"{provider_name} HTTP {resp.status_code}")
    if resp.status_code in (401, 403):
        raise ProviderUnavailableError(f"{provider_name} auth error HTTP {resp.status_code}")
    if resp.status_code >= 400:
        raise ProviderError(f"{provider_name} HTTP {resp.status_code}: {resp.text[:140]}")


async def run_elevenlabs(
    text: str,
    out_path: Path,
    dialect: str,
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate hyper-realistic Arabic voiceover via ElevenLabs Multilingual v2."""
    key = get_api_key("elevenlabs_api_key", settings)
    if not key:
        raise ProviderUnavailableError("Missing ELEVENLABS_API_KEY")

    vcfg = settings.get("voice_config", DEFAULT_VOICE_CONFIG)
    voice_id = vcfg.get("elevenlabs_voice_id") or DEFAULT_VOICE_CONFIG["elevenlabs_voice_id"]
    model_id = vcfg.get("elevenlabs_model_id") or "eleven_multilingual_v2"

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    headers = {
        "xi-api-key": key,
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload = {
        "text": text,
        "model_id": model_id,
        "voice_settings": {
            "stability": 0.48,
            "similarity_boost": 0.78,
            "style": 0.35,
            "use_speaker_boost": True,
        },
    }
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        _handle_http_status(resp, "ElevenLabs")
        out_path.write_bytes(resp.content)

    duration = await asyncio.to_thread(probe_audio_duration, out_path)
    return {"path": str(out_path), "duration": duration, "voice_id": voice_id}


async def run_openai_tts(
    text: str,
    out_path: Path,
    dialect: str,
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate studio voiceover via OpenAI TTS."""
    key = get_api_key("openai_api_key", settings)
    if not key:
        raise ProviderUnavailableError("Missing OPENAI_API_KEY")

    voice = "nova" if dialect == "fusha_female" else "onyx"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {"model": "tts-1", "input": text, "voice": voice, "response_format": "mp3"}
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post("https://api.openai.com/v1/audio/speech", headers=headers, json=payload)
        _handle_http_status(resp, "OpenAI TTS")
        out_path.write_bytes(resp.content)

    duration = await asyncio.to_thread(probe_audio_duration, out_path)
    return {"path": str(out_path), "duration": duration, "voice_id": voice}


async def run_gemini_tts(
    text: str,
    out_path: Path,
    dialect: str,
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate expressive voiceover using Gemini Audio TTS endpoint."""
    import base64

    key = get_api_key("gemini_api_key", settings)
    if not key:
        raise ProviderUnavailableError("Missing GEMINI_API_KEY")

    voice_name = "Aoede" if dialect == "fusha_female" else "Charon"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent?key={key}"
    payload = {
        "contents": [{"parts": [{"text": f"اقرأ النص الإعلاني التالي بنبرة عربية احترافية ودافئة:\n{text}"}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
        },
    }
    async with httpx.AsyncClient(timeout=45.0) as client:
        resp = await client.post(url, json=payload)
        _handle_http_status(resp, "Gemini TTS")
        data = resp.json()

    part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
    pcm_bytes = base64.b64decode(part["data"])
    raw_wav = out_path.with_suffix(".raw.wav")
    with wave.open(str(raw_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(pcm_bytes)

    await asyncio.to_thread(
        subprocess.run,
        ["ffmpeg", "-y", "-i", str(raw_wav), "-codec:a", "libmp3lame", "-qscale:a", "2", str(out_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    raw_wav.unlink(missing_ok=True)
    duration = await asyncio.to_thread(probe_audio_duration, out_path)
    return {"path": str(out_path), "duration": duration, "voice_id": voice_name}


async def run_edge_tts(
    text: str,
    out_path: Path,
    dialect: str,
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    """Free neural Arabic TTS via Microsoft Edge Neural Voices (multi-dialect)."""
    vcfg = settings.get("voice_config", DEFAULT_VOICE_CONFIG)
    voices_map = vcfg.get("edge_voices", DEFAULT_VOICE_CONFIG["edge_voices"])
    voice = voices_map.get(dialect) or DEFAULT_VOICE_CONFIG["edge_voices"]["fusha"]

    communicate = edge_tts.Communicate(text=text, voice=voice, rate="+2%", pitch="-1Hz")
    await asyncio.wait_for(communicate.save(str(out_path)), timeout=25.0)

    if not out_path.exists() or out_path.stat().st_size < 100:
        raise ProviderError("Edge-TTS returned empty audio")

    duration = await asyncio.to_thread(probe_audio_duration, out_path)
    return {"path": str(out_path), "duration": duration, "voice_id": voice}


async def run_local_synth(
    text: str,
    out_path: Path,
    dialect: str,
    settings: Dict[str, Any],
) -> Dict[str, Any]:
    """Guaranteed offline fallback producing timed subtle narration cue audio."""
    duration = max(3.5, min(7.5, len(text) / 14.0))
    sr = 24000
    raw_wav = out_path.with_suffix(".wav")
    n_samples = int(sr * duration)
    with wave.open(str(raw_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n_samples):
            t = i / sr
            env = math.sin(math.pi * min(1.0, t / 0.4)) * min(1.0, max(0.0, (duration - t) / 0.5))
            # Soft warm harmonic chime bed so the video still has a pleasant audio track offline
            sample = 0.04 * env * (math.sin(2 * math.pi * 220 * t) + 0.4 * math.sin(2 * math.pi * 330 * t))
            frames += struct.pack("<h", int(max(-1.0, min(1.0, sample)) * 32767))
        wf.writeframes(bytes(frames))

    await asyncio.to_thread(
        subprocess.run,
        ["ffmpeg", "-y", "-i", str(raw_wav), "-codec:a", "libmp3lame", "-qscale:a", "4", str(out_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    raw_wav.unlink(missing_ok=True)
    return {"path": str(out_path), "duration": duration, "voice_id": "offline-cue"}


ELEVENLABS_META = ProviderMeta(
    id="elevenlabs",
    name="ElevenLabs Multilingual v2",
    stage="voice",
    tier="pro",
    description_ar="أصوات عربية واقعية جداً بنبرة إعلانية سينمائية (الخيار الأول).",
    supports_arabic=True,
    requires_key=True,
    key_id="elevenlabs_api_key",
    badge="الأفضل · احترافي",
)

OPENAI_TTS_META = ProviderMeta(
    id="openai_tts",
    name="OpenAI TTS",
    stage="voice",
    tier="pro",
    description_ar="تعليق صوتي نقي وواضح بسرعة توليد عالية.",
    supports_arabic=True,
    requires_key=True,
    key_id="openai_api_key",
    badge="احترافي",
)

GEMINI_TTS_META = ProviderMeta(
    id="gemini_tts",
    name="Google Gemini TTS",
    stage="voice",
    tier="pro",
    description_ar="أصوات تعبيرية حديثة تدعم التوجيه الأسلوبي بالعربية.",
    supports_arabic=True,
    requires_key=True,
    key_id="gemini_api_key",
    badge="احترافي · مرن",
)

EDGE_TTS_META = ProviderMeta(
    id="edge_tts",
    name="Microsoft Edge-TTS",
    stage="voice",
    tier="free",
    description_ar="بديل مجاني ممتاز بأصوات عربية عصبية متعددة اللهجات (فصحى، خليجي، مصري، شامي، ليبي).",
    supports_arabic=True,
    requires_key=False,
    badge="مجاني · فوري",
)

LOCAL_SYNTH_META = ProviderMeta(
    id="local_synth",
    name="مسار توقيت محلي (Offline)",
    stage="voice",
    tier="local",
    description_ar="مسار احتياطي أخير لضمان عدم توقف الرندر عند انقطاع الإنترنت.",
    supports_arabic=True,
    requires_key=False,
    badge="احتياطي محلي",
)

VOICE_PROVIDERS = [
    (ELEVENLABS_META, run_elevenlabs),
    (OPENAI_TTS_META, run_openai_tts),
    (GEMINI_TTS_META, run_gemini_tts),
    (EDGE_TTS_META, run_edge_tts),
    (LOCAL_SYNTH_META, run_local_synth),
]
