"""Smart Fallback Router managing multi-engine priority chains and automatic failover."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from app.config import get_api_key, load_settings
from app.models import FallbackEvent
from app.providers.base import (
    ProviderError,
    ProviderMeta,
    ProviderUnavailableError,
    QuotaExceededError,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


class SmartRouter:
    """Routes pipeline stages through prioritized providers with automatic fallback."""

    def __init__(self, registry: Dict[str, List[Tuple[ProviderMeta, Callable[..., Awaitable[Any]]]]]):
        self.registry = registry

    def get_provider_map(self, stage: str) -> Dict[str, Tuple[ProviderMeta, Callable[..., Awaitable[Any]]]]:
        return {meta.id: (meta, fn) for meta, fn in self.registry.get(stage, [])}

    def list_catalog(self) -> Dict[str, List[Dict[str, Any]]]:
        settings = load_settings()
        exhausted = set(settings.get("simulated_exhausted", []))
        disabled = set(settings.get("disabled_providers", []))
        catalog: Dict[str, List[Dict[str, Any]]] = {}

        for stage, items in self.registry.items():
            pmap = {m.id: m for m, _ in items}
            order = settings.get("priorities", {}).get(stage, [m.id for m, _ in items])
            ordered_ids = [pid for pid in order if pid in pmap] + [m.id for m, _ in items if m.id not in order]
            stage_list = []
            for idx, pid in enumerate(ordered_ids, start=1):
                meta = pmap[pid]
                key_ok = (not meta.requires_key) or bool(get_api_key(meta.key_id, settings))
                if pid in disabled:
                    status = "disabled"
                    status_ar = "معطّل"
                elif pid in exhausted:
                    status = "quota_exhausted"
                    status_ar = "نفد الرصيد (محاكاة)"
                elif not key_ok:
                    status = "needs_key"
                    status_ar = "بانتظار مفتاح API"
                else:
                    status = "ready"
                    status_ar = "جاهز للعمل"

                stage_list.append(
                    meta.to_dict(
                        {
                            "priority": idx,
                            "configured": key_ok,
                            "simulated_exhausted": pid in exhausted,
                            "disabled": pid in disabled,
                            "status": status,
                            "status_ar": status_ar,
                        }
                    )
                )
            catalog[stage] = stage_list
        return catalog

    async def execute_stage(
        self,
        stage: str,
        preferred_provider: Optional[str],
        auto_fallback: bool,
        runner_args: Dict[str, Any],
        on_event: Optional[Callable[[FallbackEvent], Awaitable[None]]] = None,
    ) -> Tuple[Any, ProviderMeta, List[FallbackEvent]]:
        """Attempt providers in priority order and record all fallback transitions."""
        settings = load_settings()
        pmap = self.get_provider_map(stage)
        priority_ids = list(settings.get("priorities", {}).get(stage, list(pmap.keys())))
        for pid in pmap:
            if pid not in priority_ids:
                priority_ids.append(pid)

        if preferred_provider and preferred_provider in pmap:
            if auto_fallback:
                priority_ids = [preferred_provider] + [p for p in priority_ids if p != preferred_provider]
            else:
                priority_ids = [preferred_provider]

        exhausted = set(settings.get("simulated_exhausted", []))
        disabled = set(settings.get("disabled_providers", []))
        events: List[FallbackEvent] = []
        last_error: Optional[Exception] = None

        async def emit(ev: FallbackEvent) -> None:
            events.append(ev)
            if on_event is not None:
                await on_event(ev)

        for pid in priority_ids:
            meta, fn = pmap[pid]

            if pid in disabled:
                await emit(
                    FallbackEvent(
                        stage=stage,
                        provider_id=pid,
                        provider_name=meta.name,
                        status="skipped",
                        reason="تم تعطيل هذا المحرك يدوياً في الإعدادات",
                        timestamp=_now_iso(),
                    )
                )
                continue

            if pid in exhausted:
                await emit(
                    FallbackEvent(
                        stage=stage,
                        provider_id=pid,
                        provider_name=meta.name,
                        status="fallback",
                        reason="تم بلوغ الحد المجاني (429 محاكاة) — جارٍ التبديل للبديل التالي",
                        timestamp=_now_iso(),
                    )
                )
                last_error = QuotaExceededError(f"{meta.name} quota exhausted (simulated)")
                if not auto_fallback:
                    break
                continue

            if meta.requires_key and not get_api_key(meta.key_id, settings):
                await emit(
                    FallbackEvent(
                        stage=stage,
                        provider_id=pid,
                        provider_name=meta.name,
                        status="skipped",
                        reason=f"مفتاح API غير مضاف ({meta.key_id}) — انتقال للبديل المتاح",
                        timestamp=_now_iso(),
                    )
                )
                last_error = ProviderUnavailableError(f"Missing key for {meta.name}")
                if not auto_fallback:
                    break
                continue

            try:
                result = await fn(settings=settings, **runner_args)
                await emit(
                    FallbackEvent(
                        stage=stage,
                        provider_id=pid,
                        provider_name=meta.name,
                        status="success",
                        reason="اكتملت المرحلة بنجاح",
                        timestamp=_now_iso(),
                    )
                )
                return result, meta, events
            except QuotaExceededError as exc:
                last_error = exc
                await emit(
                    FallbackEvent(
                        stage=stage,
                        provider_id=pid,
                        provider_name=meta.name,
                        status="fallback",
                        reason=f"انتهى الرصيد أو الحد المسموح: {exc}",
                        timestamp=_now_iso(),
                    )
                )
                if not auto_fallback:
                    break
            except (ProviderUnavailableError, ProviderError, Exception) as exc:
                last_error = exc
                await emit(
                    FallbackEvent(
                        stage=stage,
                        provider_id=pid,
                        provider_name=meta.name,
                        status="fallback" if auto_fallback else "error",
                        reason=f"تعذّر استخدام {meta.name}: {str(exc)[:140]}",
                        timestamp=_now_iso(),
                    )
                )
                if not auto_fallback:
                    break

        raise ProviderError(f"All providers failed for stage '{stage}': {last_error}")
