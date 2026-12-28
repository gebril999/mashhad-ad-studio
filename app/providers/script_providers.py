"""Script generation providers: Gemini, OpenAI, Groq, and smart Arabic fallback."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List

import httpx

from app.config import get_api_key
from app.models import AdRequest, AdScript, SceneSpec
from app.providers.base import (
    ProviderError,
    ProviderMeta,
    ProviderUnavailableError,
    QuotaExceededError,
)

STYLE_PALETTES: Dict[str, List[str]] = {
    "luxury": ["#0F0D0B", "#2A2117", "#E5A94C"],
    "energetic": ["#110E0E", "#3B1B12", "#F28B3B"],
    "modern_tech": ["#0B0F14", "#172533", "#64B5D9"],
    "warm_story": ["#12100E", "#2F261F", "#DFB484"],
}

STYLE_LABELS_AR = {
    "luxury": "سينمائي فاخر وهادئ",
    "energetic": "حماسي سريع وإيقاعي",
    "modern_tech": "تقني عصري ونظيف",
    "warm_story": "قصصي دافئ وإنساني",
}

DIALECT_LABELS_AR = {
    "fusha": "العربية الفصحى الإعلانية الجذابة",
    "fusha_female": "العربية الفصحى الإعلانية الجذابة",
    "gulf": "اللهجة الخليجية الراقية",
    "egyptian": "اللهجة المصرية الذكية واللطيفة",
    "levantine": "اللهجة الشامية الدافئة",
    "maghrebi": "العربية الفصحى المبسطة بلمسة مغاربية/ليبية قريبة من الجمهور",
}


def _build_prompt(req: AdRequest) -> str:
    scene_count = 3 if req.duration_seconds <= 18 else 4
    per_scene = round(req.duration_seconds / scene_count, 1)
    return f"""أنت مخرج إعلانات ومؤلف سيناريو عربي محترف.
حوّل فكرة المستخدم التالية إلى إعلان متكامل بصيغة JSON فقط بدون أي نص خارج JSON.

الفكرة: {req.idea}
اسم العلامة (إن وجد): {req.brand_name or "اقترح اسماً عربياً أنيقاً إن لم يُذكر"}
الدعوة لاتخاذ إجراء CTA (إن وجدت): {req.cta_text or "اطلب الآن"}
الأسلوب البصري: {STYLE_LABELS_AR.get(req.style, req.style)}
الأسلوب الصوتي/اللهجة: {DIALECT_LABELS_AR.get(req.dialect, "فصحى")}
عدد المشاهد المطلوب: {scene_count} مشاهد (متوسط مدة المشهد حوالي {per_scene} ثوانٍ).

أعد كائن JSON بهذه البنية الدقيقة:
{{
  "title": "عنوان قصير وأنيق للإعلان",
  "hook": "الجملة الافتتاحية الخاطفة",
  "brand_name": "اسم العلامة",
  "cta": "عبارة ختامية قصيرة للتحويل",
  "music_mood": "{req.style}",
  "scenes": [
    {{
      "index": 1,
      "title": "اسم قصير للمشهد (2-3 كلمات)",
      "narration": "نص التعليق الصوتي بالعربية، قصير ومناسب للزمن ({per_scene} ثوانٍ تقريباً)، بدون رموز أو أقواس",
      "visual_prompt": "وصف بصري سينمائي بالإنجليزية للمحرك البصري",
      "search_keywords": "2-3 English stock video search keywords",
      "mood": "{req.style}",
      "duration_hint": {per_scene}
    }}
  ]
}}"""


def _extract_json(raw: str) -> Dict[str, Any]:
    raw = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if fence:
        raw = fence.group(1)
    else:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            raw = raw[start : end + 1]
    return json.loads(raw)


def _parse_script(payload: Dict[str, Any], req: AdRequest, meta: ProviderMeta) -> AdScript:
    palette = STYLE_PALETTES.get(req.style, STYLE_PALETTES["luxury"])
    scenes_raw = payload.get("scenes") or []
    scenes: List[SceneSpec] = []
    for idx, sc in enumerate(scenes_raw, start=1):
        scenes.append(
            SceneSpec(
                index=idx,
                title=str(sc.get("title") or f"مشهد {idx}"),
                narration=str(sc.get("narration") or req.idea).strip(),
                visual_prompt=str(sc.get("visual_prompt") or "cinematic luxury product lighting"),
                search_keywords=str(sc.get("search_keywords") or "luxury product"),
                mood=str(sc.get("mood") or req.style),
                duration_hint=float(sc.get("duration_hint") or (req.duration_seconds / max(len(scenes_raw), 1))),
                accent_color=palette[2],
            )
        )
    if not scenes:
        raise ProviderError("LLM returned empty scenes list")
    return AdScript(
        title=str(payload.get("title") or req.idea[:48]),
        hook=str(payload.get("hook") or scenes[0].narration),
        brand_name=str(req.brand_name or payload.get("brand_name") or "مِشهد ستوديو"),
        cta=str(req.cta_text or payload.get("cta") or "اكتشف التجربة الآن"),
        music_mood=str(payload.get("music_mood") or req.style),
        palette=palette,
        scenes=scenes,
        provider_id=meta.id,
        provider_name=meta.name,
    )


def _handle_http_status(resp: httpx.Response, provider_name: str) -> None:
    if resp.status_code in (402, 429):
        raise QuotaExceededError(f"{provider_name} HTTP {resp.status_code}")
    if resp.status_code == 401 or resp.status_code == 403:
        raise ProviderUnavailableError(f"{provider_name} auth error HTTP {resp.status_code}")
    if resp.status_code >= 400:
        raise ProviderError(f"{provider_name} HTTP {resp.status_code}: {resp.text[:120]}")


async def run_gemini(req: AdRequest, settings: Dict[str, Any]) -> AdScript:
    key = get_api_key("gemini_api_key", settings)
    if not key:
        raise ProviderUnavailableError("Missing GEMINI_API_KEY")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
    body = {
        "contents": [{"parts": [{"text": _build_prompt(req)}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(url, json=body)
        _handle_http_status(resp, "Gemini")
        data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return _parse_script(_extract_json(text), req, GEMINI_META)


async def run_openai(req: AdRequest, settings: Dict[str, Any]) -> AdScript:
    key = get_api_key("openai_api_key", settings)
    if not key:
        raise ProviderUnavailableError("Missing OPENAI_API_KEY")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": _build_prompt(req)}],
        "response_format": {"type": "json_object"},
        "temperature": 0.7,
    }
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post("https://api.openai.com/v1/chat/completions", headers=headers, json=body)
        _handle_http_status(resp, "OpenAI")
        data = resp.json()
    text = data["choices"][0]["message"]["content"]
    return _parse_script(_extract_json(text), req, OPENAI_META)


async def run_groq(req: AdRequest, settings: Dict[str, Any]) -> AdScript:
    key = get_api_key("groq_api_key", settings)
    if not key:
        raise ProviderUnavailableError("Missing GROQ_API_KEY")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {
        "model": "llama-3.3-70b-versatile",
        "messages": [{"role": "user", "content": _build_prompt(req)}],
        "response_format": {"type": "json_object"},
        "temperature": 0.7,
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=body)
        _handle_http_status(resp, "Groq")
        data = resp.json()
    text = data["choices"][0]["message"]["content"]
    return _parse_script(_extract_json(text), req, GROQ_META)


async def run_smart_template(req: AdRequest, settings: Dict[str, Any]) -> AdScript:
    """Zero-cost intelligent local Arabic ad scriptwriter tailored to industry & style."""
    idea_clean = req.idea.strip().rstrip(".،")
    lower = idea_clean.lower()

    if any(k in lower for k in ["عطر", "perfume", "عود", "بخور", "مسك", "رائح"]):
        keywords = "luxury perfume bottle"
        scene_titles = ["الانطباع الأول", "سحر التفاصيل", "بصمتك الخاصة", "اقتنِ الفخامة"]
        brand = req.brand_name or "دار العود"
        category = "عطر"
    elif any(k in lower for k in ["قهو", "إسبريسو", "كافيه", "مقهى", "coffee", "espresso", "لاتيه"]):
        keywords = "espresso coffee pour"
        scene_titles = ["لحظة الصباح", "التحميص المتقن", "مذاق لا يُنسى", "ابدأ يومك"]
        brand = req.brand_name or "محمصة سَمر"
        category = "قهوة"
    elif any(k in lower for k in ["تطبيق", "برمج", "سماع", "هاتف", "تقن", "ذكاء", "app", "tech", "watch", "ساع"]):
        keywords = "modern technology dark studio"
        scene_titles = ["المستقبل يبدأ هنا", "أداء بلا حدود", "تصميم استثنائي", "جرّبه الآن"]
        brand = req.brand_name or "مِدار"
        category = "تقنية"
    elif any(k in lower for k in ["مطعم", "برجر", "طعام", "أكل", "شوكولا", "حلا", "مخبز"]):
        keywords = "gourmet food dark lighting"
        scene_titles = ["شغف النكهة", "مكونات طازجة", "تجربة متكاملة", "تذوّق الفرق"]
        brand = req.brand_name or "مطبخ أصيل"
        category = "ضيافة"
    else:
        keywords = "cinematic architecture studio"
        scene_titles = ["الفكرة", "التميّز الحقيقي", "القيمة المضافة", "خطوتك القادمة"]
        brand = req.brand_name or "مِشهد"
        category = "عام"

    cta = req.cta_text.strip() if req.cta_text else "اكتشف التجربة الآن"

    if req.dialect == "egyptian":
        hooks = {
            "عطر": f"فيه روايح بتعدّي، وفيه روايح بتسيب بصمة.. {idea_clean}.",
            "قهوة": f"صباحك مش بيكمل غير بفنجان مظبوط.. {idea_clean}.",
            "تقنية": f"ليه ترضى بالعادي لما ممكن تعيش المستقبل؟ {idea_clean}.",
        }
        narrations = [
            hooks.get(category, f"عايز نتيجة تفرق بجد من أول مرة؟ {idea_clean}."),
            "كل تفصيلة اتعملت بعناية علشان تديك أعلى جودة وأسهل تجربة.",
            f"اختار {brand} وعيش إحساس مختلف يستاهل وقتك وذوقك.",
            f"{cta}، وخليك دايماً سابق بخطوة.",
        ]
    elif req.dialect == "gulf":
        hooks = {
            "عطر": f"الفخامة ما تحتاج ضجيج.. حضورك يكفي. {idea_clean}.",
            "قهوة": f"بعض اللحظات تستاهل نكهة ما تنسى.. {idea_clean}.",
            "تقنية": f"صممنا لك تجربة تسبق وقتها بكل أناقة.. {idea_clean}.",
        }
        narrations = [
            hooks.get(category, f"لأن ذوقك يستاهل الأفضل دائماً.. {idea_clean}."),
            "جودة متقنة وتفاصيل دقيقة تجمع بين الأصالة والأسلوب العصري.",
            f"مع {brand}، كل تجربة تتحوّل لقصة تميّز تبقى في الذاكرة.",
            f"{cta} اليوم، وخلّ حضورك غير.",
        ]
    else:
        hooks = {
            "عطر": f"بعض اللحظات لا تُنسى، وبعض الروائح تُحكى.. {idea_clean}.",
            "قهوة": f"في كل رشفة حكاية إتقان تبدأ من أول لحظة.. {idea_clean}.",
            "تقنية": f"عندما يلتقي التصميم الدقيق بالأداء الذكي.. {idea_clean}.",
        }
        narrations = [
            hooks.get(category, f"كل فكرة عظيمة تبدأ بتجربة مختلفة.. {idea_clean}."),
            "اهتمام دقيق بأدق التفاصيل، ليمنحك جودة استثنائية تليق بتوقعاتك.",
            f"اكتشف مع {brand} توازناً فريداً بين الأناقة، البساطة، والنتائج الملموسة.",
            f"{cta} مع {brand}، واجعل كل لحظة استثنائية.",
        ]

    scene_count = 3 if req.duration_seconds <= 18 else 4
    per_scene = round(req.duration_seconds / scene_count, 1)
    palette = STYLE_PALETTES.get(req.style, STYLE_PALETTES["luxury"])

    if scene_count == 3:
        selected_narrations = [narrations[0], narrations[1], f"{narrations[3]}"]
        selected_titles = [scene_titles[0], scene_titles[1], scene_titles[3]]
    else:
        selected_narrations = narrations
        selected_titles = scene_titles

    scenes = [
        SceneSpec(
            index=i + 1,
            title=selected_titles[i],
            narration=selected_narrations[i],
            visual_prompt=f"cinematic {req.style} commercial scene for {keywords}, scene {i+1}",
            search_keywords=keywords,
            mood=req.style,
            duration_hint=per_scene,
            accent_color=palette[2],
        )
        for i in range(scene_count)
    ]

    short_idea = " ".join(idea_clean.split()[:5])
    if len(idea_clean.split()) > 5:
        short_idea += "…"
    return AdScript(
        title=f"إعلان {brand} — {short_idea}",
        hook=selected_narrations[0],
        brand_name=brand,
        cta=cta,
        music_mood=req.style,
        palette=palette,
        scenes=scenes,
        provider_id=SMART_TEMPLATE_META.id,
        provider_name=SMART_TEMPLATE_META.name,
    )


GEMINI_META = ProviderMeta(
    id="gemini",
    name="Google Gemini 2.5 Flash",
    stage="script",
    tier="pro",
    description_ar="تأليف سيناريوهات إعلانية عربية دقيقة وتقسيم مشاهد ذكي.",
    supports_arabic=True,
    requires_key=True,
    key_id="gemini_api_key",
    badge="احترافي · سريع",
)

OPENAI_META = ProviderMeta(
    id="openai",
    name="OpenAI GPT-4o mini",
    stage="script",
    tier="pro",
    description_ar="صياغة إعلانية إبداعية متعددة اللهجات بهيكل JSON متماسك.",
    supports_arabic=True,
    requires_key=True,
    key_id="openai_api_key",
    badge="احترافي",
)

GROQ_META = ProviderMeta(
    id="groq",
    name="Groq (Llama 3.3 70B)",
    stage="script",
    tier="free",
    description_ar="استجابة فائقة السرعة وممتاز كبديل مجاني/منخفض التكلفة.",
    supports_arabic=True,
    requires_key=True,
    key_id="groq_api_key",
    badge="بديل سريع",
)

SMART_TEMPLATE_META = ProviderMeta(
    id="smart_template",
    name="مؤلف مِشهد المحلي",
    stage="script",
    tier="local",
    description_ar="محرك سيناريو عربي محلي يعمل فوراً بلا مفتاح API أو حدود رصيد.",
    supports_arabic=True,
    requires_key=False,
    badge="مجاني · محلي",
)

SCRIPT_PROVIDERS = [
    (GEMINI_META, run_gemini),
    (OPENAI_META, run_openai),
    (GROQ_META, run_groq),
    (SMART_TEMPLATE_META, run_smart_template),
]
