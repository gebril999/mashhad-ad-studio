"""End-to-end 5-stage AI Ad Production pipeline with live progress and fallback events."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from app.assembler import assemble_final_ad
from app.config import PROJECTS_DIR
from app.models import AdRequest, AdScript, FallbackEvent
from app.providers.music_providers import MUSIC_PROVIDERS
from app.providers.script_providers import SCRIPT_PROVIDERS
from app.providers.visual_providers import VISUAL_PROVIDERS
from app.providers.voice_providers import VOICE_PROVIDERS
from app.router_engine import SmartRouter

ROUTER = SmartRouter(
    {
        "script": SCRIPT_PROVIDERS,
        "voice": VOICE_PROVIDERS,
        "visual": VISUAL_PROVIDERS,
        "music": MUSIC_PROVIDERS,
    }
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def run_ad_pipeline(
    req: AdRequest,
    on_progress: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
    job_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute the full modular studio pipeline and return persisted project metadata."""
    jid = job_id or f"ad_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    job_dir = PROJECTS_DIR / jid
    job_dir.mkdir(parents=True, exist_ok=True)
    fallback_log: List[Dict[str, Any]] = []
    seen_skips = set()

    async def notify(stage: str, percent: int, message_ar: str, extra: Dict[str, Any] | None = None) -> None:
        payload: Dict[str, Any] = {
            "type": "progress",
            "job_id": jid,
            "stage": stage,
            "percent": percent,
            "message": message_ar,
        }
        if extra:
            payload.update(extra)
        if on_progress:
            await on_progress(payload)

    async def handle_fallback(ev: FallbackEvent) -> None:
        dedupe_key = (ev.stage, ev.provider_id, ev.status)
        if ev.status in ("skipped", "fallback", "success") and dedupe_key in seen_skips:
            return
        seen_skips.add(dedupe_key)
        item = ev.model_dump()
        fallback_log.append(item)
        if on_progress:
            await on_progress({"type": "fallback", "job_id": jid, "event": item})

    # ── Stage 1: Script & Storyboard ─────────────────────────────────────────
    await notify("script", 10, "تحليل الفكرة وكتابة السيناريو وتقسيم المشاهد…")
    script, script_meta, _ = await ROUTER.execute_stage(
        stage="script",
        preferred_provider=req.preferred_script_provider,
        auto_fallback=req.auto_fallback,
        runner_args={"req": req},
        on_event=handle_fallback,
    )
    assert isinstance(script, AdScript)
    await notify(
        "script",
        24,
        f"اكتمل السيناريو ({len(script.scenes)} مشاهد) عبر {script_meta.name}",
        {"script": script.model_dump(), "provider": script_meta.name},
    )

    # ── Stage 2: Voiceover Generation (Independent Engine!) ──────────────────
    await notify("voice", 30, "توليد التعليق الصوتي العربي لكل مشهد…")
    voice_engines_used: List[str] = []
    for idx, scene in enumerate(script.scenes, start=1):
        audio_out = job_dir / f"voice_{scene.index}.mp3"
        v_res, v_meta, _ = await ROUTER.execute_stage(
            stage="voice",
            preferred_provider=req.preferred_voice_provider,
            auto_fallback=req.auto_fallback,
            runner_args={"text": scene.narration, "out_path": audio_out, "dialect": req.dialect},
            on_event=handle_fallback,
        )
        scene.audio_path = v_res["path"]
        scene.audio_duration = round(float(v_res["duration"]), 2)
        scene.audio_provider = v_meta.name
        scene.audio_url = f"/media/{jid}/{audio_out.name}"
        if v_meta.name not in voice_engines_used:
            voice_engines_used.append(v_meta.name)
        pct = 30 + int((idx / len(script.scenes)) * 22)
        await notify("voice", pct, f"تم تسجيل صوت المشهد {idx}/{len(script.scenes)} عبر {v_meta.name}")

    # ── Stage 3: Visuals / Video Clips (Independent Engine!) ─────────────────
    await notify("visual", 56, "إنشاء المشاهد البصرية بشكل مستقل عن الصوت…")
    visual_engines_used: List[str] = []
    for idx, scene in enumerate(script.scenes, start=1):
        vis_res, vis_meta, _ = await ROUTER.execute_stage(
            stage="visual",
            preferred_provider=req.preferred_visual_provider,
            auto_fallback=req.auto_fallback,
            runner_args={
                "scene": scene,
                "out_dir": job_dir,
                "aspect_ratio": req.aspect_ratio,
                "style": req.style,
                "palette": script.palette,
            },
            on_event=handle_fallback,
        )
        scene.visual_path = vis_res["path"]
        scene.visual_kind = vis_res["kind"]
        scene.visual_provider = vis_meta.name
        preview_file = Path(vis_res.get("preview_path") or vis_res["path"]).name
        scene.preview_image_url = f"/media/{jid}/{preview_file}"
        if vis_meta.name not in visual_engines_used:
            visual_engines_used.append(vis_meta.name)
        pct = 56 + int((idx / len(script.scenes)) * 18)
        await notify("visual", pct, f"اكتمل المشهد البصري {idx}/{len(script.scenes)} عبر {vis_meta.name}")

    # ── Stage 4: Ambient Music Bed ───────────────────────────────────────────
    est_total = sum((s.audio_duration or 4.5) + 0.45 for s in script.scenes)
    music_path: Optional[Path] = None
    music_provider_name = "بدون موسيقى"
    if req.include_music:
        await notify("music", 78, "تجهيز خلفية موسيقية سينمائية خالية من الحقوق…")
        m_out = job_dir / "music.mp3"
        _, m_meta, _ = await ROUTER.execute_stage(
            stage="music",
            preferred_provider=None,
            auto_fallback=True,
            runner_args={"out_path": m_out, "duration": max(10.0, est_total + 1.5), "mood": script.music_mood},
            on_event=handle_fallback,
        )
        music_path = m_out
        music_provider_name = m_meta.name

    # ── Stage 5: FFmpeg Final Multi-Track Assembly ───────────────────────────
    await notify("assembly", 86, "دمج الفيديو + الصوت + الموسيقى + النصوص العربية عبر FFmpeg…")

    async def on_scene_render(idx: int, total: int) -> None:
        pct = 86 + int((idx / max(total, 1)) * 11)
        await notify("assembly", pct, f"دمج المشهد {idx}/{total} مع الصوت والترجمة…")

    final_mp4, final_duration = await assemble_final_ad(
        script=script,
        scenes=script.scenes,
        aspect_ratio=req.aspect_ratio,
        job_dir=job_dir,
        music_path=music_path,
        include_captions=req.include_captions,
        on_scene=on_scene_render,
    )

    first_preview = script.scenes[0].preview_image_url if script.scenes else None
    project_meta: Dict[str, Any] = {
        "id": jid,
        "created_at": _utc_now(),
        "request": req.model_dump(),
        "title": script.title,
        "brand_name": script.brand_name,
        "cta": script.cta,
        "style": req.style,
        "aspect_ratio": req.aspect_ratio,
        "dialect": req.dialect,
        "duration": final_duration,
        "video_url": f"/media/{jid}/{final_mp4.name}",
        "thumbnail_url": first_preview,
        "music_url": f"/media/{jid}/music.mp3" if music_path else None,
        "script": script.model_dump(),
        "engines_used": {
            "script": script_meta.name,
            "voice": voice_engines_used,
            "visual": visual_engines_used,
            "music": music_provider_name,
            "assembler": "FFmpeg 6.1 (H.264 / AAC)",
        },
        "fallback_events": fallback_log,
        "fallback_count": sum(1 for e in fallback_log if e["status"] in ("fallback", "skipped")),
    }

    (job_dir / "meta.json").write_text(json.dumps(project_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    await notify("done", 100, "تم إنتاج الإعلان الكامل بنجاح!", {"project": project_meta})
    return project_meta


def list_projects() -> List[Dict[str, Any]]:
    projects: List[Dict[str, Any]] = []
    if not PROJECTS_DIR.exists():
        return projects
    for meta_file in sorted(PROJECTS_DIR.glob("*/meta.json"), reverse=True):
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            projects.append(data)
        except Exception:
            continue
    projects.sort(key=lambda p: p.get("created_at", ""), reverse=True)
    return projects
