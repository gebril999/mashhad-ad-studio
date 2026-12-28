"""Application configuration, directory paths, and persisted settings management."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PROJECTS_DIR = DATA_DIR / "projects"
ASSETS_DIR = BASE_DIR / "static" / "assets"
SETTINGS_FILE = DATA_DIR / "settings.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
ASSETS_DIR.mkdir(parents=True, exist_ok=True)

# Default priority order per stage (Pro engines first, free fallbacks last)
DEFAULT_PRIORITIES: Dict[str, List[str]] = {
    "script": ["gemini", "openai", "groq", "smart_template"],
    "voice": ["elevenlabs", "openai_tts", "gemini_tts", "edge_tts", "local_synth"],
    "visual": ["kling_placeholder", "pexels", "pixabay", "cinema_motion"],
    "music": ["library_synth"],
}

# Mapping of secret environment variables to provider IDs
KEY_FIELDS: List[Dict[str, str]] = [
    {"id": "elevenlabs_api_key", "label": "ElevenLabs API Key", "env": "ELEVENLABS_API_KEY", "provider": "elevenlabs"},
    {"id": "gemini_api_key", "label": "Google Gemini API Key", "env": "GEMINI_API_KEY", "provider": "gemini"},
    {"id": "openai_api_key", "label": "OpenAI API Key", "env": "OPENAI_API_KEY", "provider": "openai"},
    {"id": "groq_api_key", "label": "Groq API Key", "env": "GROQ_API_KEY", "provider": "groq"},
    {"id": "pexels_api_key", "label": "Pexels API Key", "env": "PEXELS_API_KEY", "provider": "pexels"},
    {"id": "pixabay_api_key", "label": "Pixabay API Key", "env": "PIXABAY_API_KEY", "provider": "pixabay"},
    {"id": "kling_api_key", "label": "Kling / Video AI Key", "env": "KLING_API_KEY", "provider": "kling_placeholder"},
]

DEFAULT_VOICE_CONFIG: Dict[str, Any] = {
    "elevenlabs_voice_id": "pNInz6obpgDQGcFmaJgB",
    "elevenlabs_model_id": "eleven_multilingual_v2",
    "edge_voices": {
        "fusha": "ar-SA-HamedNeural",
        "fusha_female": "ar-SA-ZariyahNeural",
        "gulf": "ar-AE-HamdanNeural",
        "egyptian": "ar-EG-ShakirNeural",
        "levantine": "ar-SY-LaithNeural",
        "maghrebi": "ar-LY-OmarNeural",
    },
}


def load_settings() -> Dict[str, Any]:
    """Load persisted settings merged with defaults and environment variables."""
    data: Dict[str, Any] = {
        "priorities": {k: list(v) for k, v in DEFAULT_PRIORITIES.items()},
        "api_keys": {},
        "simulated_exhausted": [],
        "disabled_providers": [],
        "voice_config": dict(DEFAULT_VOICE_CONFIG),
        "auto_fallback": True,
    }
    if SETTINGS_FILE.exists():
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(saved.get("priorities"), dict):
                for stage, defaults in DEFAULT_PRIORITIES.items():
                    saved_list = saved["priorities"].get(stage)
                    if isinstance(saved_list, list) and saved_list:
                        # Keep known providers and append any new defaults missing from saved file
                        cleaned = [p for p in saved_list if p in defaults]
                        for p in defaults:
                            if p not in cleaned:
                                cleaned.append(p)
                        data["priorities"][stage] = cleaned
            if isinstance(saved.get("api_keys"), dict):
                data["api_keys"] = {k: str(v).strip() for k, v in saved["api_keys"].items() if v}
            if isinstance(saved.get("simulated_exhausted"), list):
                data["simulated_exhausted"] = [str(x) for x in saved["simulated_exhausted"]]
            if isinstance(saved.get("disabled_providers"), list):
                data["disabled_providers"] = [str(x) for x in saved["disabled_providers"]]
            if isinstance(saved.get("auto_fallback"), bool):
                data["auto_fallback"] = saved["auto_fallback"]
            if isinstance(saved.get("voice_config"), dict):
                merged = dict(DEFAULT_VOICE_CONFIG)
                merged.update(saved["voice_config"])
                data["voice_config"] = merged
        except Exception:
            pass
    return data


def save_settings(settings: Dict[str, Any]) -> None:
    """Persist settings safely to JSON."""
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


def get_api_key(key_id: str, settings: Dict[str, Any] | None = None) -> str:
    """Resolve an API key from runtime settings first, falling back to env vars."""
    s = settings if settings is not None else load_settings()
    val = s.get("api_keys", {}).get(key_id, "").strip()
    if val:
        return val
    for field in KEY_FIELDS:
        if field["id"] == key_id:
            return os.environ.get(field["env"], "").strip()
    return ""


def masked_key_status(settings: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
    """Return key configuration status without exposing secret values."""
    s = settings if settings is not None else load_settings()
    result = []
    for field in KEY_FIELDS:
        raw = get_api_key(field["id"], s)
        result.append(
            {
                "id": field["id"],
                "label": field["label"],
                "env": field["env"],
                "provider": field["provider"],
                "configured": bool(raw),
                "preview": (raw[:4] + "••••" + raw[-3:]) if len(raw) > 8 else ("••••" if raw else ""),
            }
        )
    return result
