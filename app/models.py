"""Pydantic schemas for the AI Ad Studio pipeline and API."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

AspectRatio = Literal["9:16", "16:9", "1:1"]
AdStyle = Literal["luxury", "energetic", "modern_tech", "warm_story"]
Dialect = Literal["fusha", "fusha_female", "gulf", "egyptian", "levantine", "maghrebi"]


class AdRequest(BaseModel):
    idea: str = Field(..., min_length=4, max_length=600, description="Single user idea for the ad")
    brand_name: Optional[str] = Field(default="", max_length=80)
    cta_text: Optional[str] = Field(default="", max_length=80)
    style: AdStyle = "luxury"
    aspect_ratio: AspectRatio = "9:16"
    dialect: Dialect = "fusha"
    duration_seconds: int = Field(default=20, ge=10, le=60)
    auto_fallback: bool = True
    preferred_script_provider: Optional[str] = None
    preferred_voice_provider: Optional[str] = None
    preferred_visual_provider: Optional[str] = None
    include_music: bool = True
    include_captions: bool = True


class SceneSpec(BaseModel):
    index: int
    title: str
    narration: str
    visual_prompt: str
    search_keywords: str
    mood: str = "cinematic"
    duration_hint: float = 5.0
    accent_color: str = "#E5A94C"
    # Populated during pipeline execution
    audio_path: Optional[str] = None
    audio_duration: Optional[float] = None
    audio_provider: Optional[str] = None
    visual_path: Optional[str] = None
    visual_kind: Optional[str] = None  # "video" or "image"
    visual_provider: Optional[str] = None
    preview_image_url: Optional[str] = None
    audio_url: Optional[str] = None


class AdScript(BaseModel):
    title: str
    hook: str
    brand_name: str
    cta: str
    music_mood: str = "luxury"
    palette: List[str] = Field(default_factory=lambda: ["#161412", "#2C2419", "#E5A94C"])
    scenes: List[SceneSpec]
    provider_id: Optional[str] = None
    provider_name: Optional[str] = None


class FallbackEvent(BaseModel):
    stage: str
    provider_id: str
    provider_name: str
    status: Literal["success", "fallback", "skipped", "error"]
    reason: str
    timestamp: str


class SettingsUpdate(BaseModel):
    priorities: Optional[Dict[str, List[str]]] = None
    api_keys: Optional[Dict[str, str]] = None
    clear_keys: Optional[List[str]] = None
    simulated_exhausted: Optional[List[str]] = None
    disabled_providers: Optional[List[str]] = None
    auto_fallback: Optional[bool] = None
    voice_config: Optional[Dict[str, Any]] = None
