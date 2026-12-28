"""FastAPI backend for Mashhad AI Video & Ad Production Studio."""

from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any, AsyncGenerator, Dict

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.config import (
    BASE_DIR,
    KEY_FIELDS,
    PROJECTS_DIR,
    load_settings,
    masked_key_status,
    save_settings,
)
from app.models import AdRequest, SettingsUpdate
from app.pipeline import ROUTER, list_projects, run_ad_pipeline

STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Mashhad AI Ad Studio", version="1.0.0")


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "projects_count": len(list_projects()),
    }


@app.get("/api/engines")
async def get_engines() -> Dict[str, Any]:
    settings = load_settings()
    return {
        "catalog": ROUTER.list_catalog(),
        "keys": masked_key_status(settings),
        "auto_fallback": settings.get("auto_fallback", True),
        "simulated_exhausted": settings.get("simulated_exhausted", []),
        "disabled_providers": settings.get("disabled_providers", []),
        "voice_config": settings.get("voice_config", {}),
    }


@app.put("/api/settings")
async def update_settings(update: SettingsUpdate) -> Dict[str, Any]:
    settings = load_settings()
    if update.priorities is not None:
        for stage, plist in update.priorities.items():
            if stage in settings["priorities"] and isinstance(plist, list):
                settings["priorities"][stage] = plist
    if update.api_keys is not None:
        valid_ids = {f["id"] for f in KEY_FIELDS}
        for k, v in update.api_keys.items():
            if k in valid_ids and v is not None and v.strip():
                settings["api_keys"][k] = v.strip()
    if update.clear_keys:
        for k in update.clear_keys:
            settings["api_keys"].pop(k, None)
    if update.simulated_exhausted is not None:
        settings["simulated_exhausted"] = list(dict.fromkeys(update.simulated_exhausted))
    if update.disabled_providers is not None:
        settings["disabled_providers"] = list(dict.fromkeys(update.disabled_providers))
    if update.auto_fallback is not None:
        settings["auto_fallback"] = update.auto_fallback
    if update.voice_config is not None:
        settings["voice_config"].update(update.voice_config)

    save_settings(settings)
    return await get_engines()


@app.post("/api/generate/stream")
async def generate_ad_stream(req: AdRequest) -> StreamingResponse:
    """Run the 5-stage pipeline and stream real-time SSE progress & fallback events."""
    queue: asyncio.Queue[Dict[str, Any] | None] = asyncio.Queue()

    async def on_progress(payload: Dict[str, Any]) -> None:
        await queue.put(payload)

    async def worker() -> None:
        try:
            await run_ad_pipeline(req, on_progress=on_progress)
        except Exception as exc:
            await queue.put({"type": "error", "message": str(exc)})
        finally:
            await queue.put(None)

    task = asyncio.create_task(worker())

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/generate")
async def generate_ad_sync(req: AdRequest) -> Dict[str, Any]:
    return await run_ad_pipeline(req)


@app.get("/api/projects")
async def api_list_projects() -> Dict[str, Any]:
    return {"projects": list_projects()}


@app.get("/api/projects/{project_id}")
async def api_get_project(project_id: str) -> Dict[str, Any]:
    meta_file = PROJECTS_DIR / project_id / "meta.json"
    if not meta_file.exists():
        raise HTTPException(status_code=404, detail="المشروع غير موجود")
    return json.loads(meta_file.read_text(encoding="utf-8"))


@app.delete("/api/projects/{project_id}")
async def api_delete_project(project_id: str) -> Dict[str, Any]:
    proj_dir = (PROJECTS_DIR / project_id).resolve()
    if proj_dir.parent != PROJECTS_DIR.resolve() or not proj_dir.exists():
        raise HTTPException(status_code=404, detail="المشروع غير موجود")
    shutil.rmtree(proj_dir)
    return {"deleted": project_id}


# Static mounts for generated videos/audio/images and UI files
app.mount("/media", StaticFiles(directory=str(PROJECTS_DIR)), name="media")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))
