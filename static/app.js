/* Mashhad AI Ad Studio — Interactive Client Controller */

const STAGE_LABELS = {
  script: "كتابة السيناريو",
  voice: "التعليق الصوتي",
  visual: "الفيديو والمشاهد",
  music: "الموسيقى",
};

const SHOWCASE_FRAMES = [
  "/static/assets/luxury_perfume.jpg",
  "/static/assets/artisan_coffee.jpg",
  "/static/assets/modern_tech.jpg",
  "/static/assets/warm_story.jpg",
];

const IDEA_PRESETS = [
  {
    idea: "عطر شرقي فاخر بنفحات العود المدخن والعنبر الذهبي يمنحك حضوراً لا يُنسى في كل أمسية",
    brand: "دار العود",
    cta: "اكتشف العطر",
    style: "luxury",
    dialect: "fusha",
  },
  {
    idea: "إسبريسو مختص محمص طازجاً يوقظ حواسك بكريما غنية ورائحة تأسر الصباح",
    brand: "محمصة سَمر",
    cta: "اطلب قهوتك الآن",
    style: "energetic",
    dialect: "gulf",
  },
  {
    idea: "سماعات لاسلكية من التيتانيوم بعزل ضوضاء ذكي وصوت نقي يرافقك أينما كنت",
    brand: "مِدار",
    cta: "تسوّق الإصدار",
    style: "modern_tech",
    dialect: "fusha",
  },
  {
    idea: "استوديو تصميم معماري يحوّل المساحات اليومية إلى لوحات هادئة مفعمة بالضوء الطبيعي",
    brand: "أثَر",
    cta: "احجز استشارة",
    style: "warm_story",
    dialect: "egyptian",
  },
];

const state = {
  ratio: "9:16",
  style: "luxury",
  currentProject: null,
  selectedSceneIndex: 0,
  enginesData: null,
  projects: [],
  showcaseIdx: 0,
  isGenerating: false,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

let toastTimer = null;
function showToast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3200);
}

function fmtTime(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const mins = String(Math.floor(s / 60)).padStart(2, "0");
  const rem = (s % 60).toFixed(1).padStart(4, "0");
  return `${mins}:${rem}`;
}

function escapeHtml(text) {
  return String(text || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

// ── Navigation ─────────────────────────────────────────────────────────────
function switchView(viewName) {
  $$(".nav-tab").forEach((btn) => {
    const active = btn.dataset.view === viewName;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  $$(".view").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${viewName}`);
  });
  if (viewName === "library") loadProjects();
  if (viewName === "engines") loadEngines();
}

// ── Showcase Ambient Cycle ─────────────────────────────────────────────────
function startShowcaseCycle() {
  setInterval(() => {
    if (state.currentProject || state.isGenerating) return;
    const img = $("#showcase-img");
    if (!img) return;
    state.showcaseIdx = (state.showcaseIdx + 1) % SHOWCASE_FRAMES.length;
    img.style.opacity = "0.35";
    setTimeout(() => {
      img.src = SHOWCASE_FRAMES[state.showcaseIdx];
      img.style.opacity = "1";
    }, 320);
  }, 5500);
}

// ── Monitor Ratio Helper ───────────────────────────────────────────────────
function applyMonitorRatio(ratio) {
  const frame = $("#monitor-frame");
  frame.classList.remove("ratio-9-16", "ratio-16-9", "ratio-1-1");
  frame.classList.add(`ratio-${ratio.replace(":", "-")}`);
}

// ── Render Progress Helpers ────────────────────────────────────────────────
const RING_CIRC = 213.6;
const STEP_ORDER = ["script", "voice", "visual", "music", "assembly"];

function setRenderProgress(stage, percent, message) {
  $("#showcase-state").classList.add("hidden");
  $("#result-video").classList.add("hidden");
  $("#render-state").classList.remove("hidden");
  const clamped = Math.max(0, Math.min(100, percent));
  $("#ring-progress").style.strokeDashoffset = String(RING_CIRC * (1 - clamped / 100));
  $("#render-percent").textContent = `${clamped}%`;
  $("#render-message").textContent = message;

  const curIdx = STEP_ORDER.indexOf(stage);
  $$("#render-steps span").forEach((el) => {
    const idx = STEP_ORDER.indexOf(el.dataset.step);
    el.classList.remove("active", "done");
    if (stage === "done" || (curIdx !== -1 && idx < curIdx)) {
      el.classList.add("done");
    } else if (idx === curIdx) {
      el.classList.add("active");
    }
  });
}

function appendFallbackEvent(ev) {
  const box = $("#fallback-log-box");
  const list = $("#fallback-log-list");
  box.classList.remove("hidden");
  const li = document.createElement("li");
  li.className = `is-${ev.status}`;
  const stageAr = STAGE_LABELS[ev.stage] || ev.stage;
  li.innerHTML = `
    <strong>[${escapeHtml(stageAr)}] ${escapeHtml(ev.provider_name)}</strong>
    <span>— ${escapeHtml(ev.reason)}</span>
    <span class="ts">${escapeHtml(ev.timestamp || "")}</span>
  `;
  list.appendChild(li);
  list.scrollTop = list.scrollHeight;
}

// ── Load Completed Project into Studio Stage ───────────────────────────────
function loadProjectIntoStage(project) {
  state.currentProject = project;
  state.selectedSceneIndex = 0;

  applyMonitorRatio(project.aspect_ratio || "9:16");
  $("#showcase-state").classList.add("hidden");
  $("#render-state").classList.add("hidden");

  const video = $("#result-video");
  video.classList.remove("hidden");
  video.src = project.video_url;
  video.load();

  $("#stage-title").textContent = project.title || "الإعلان المكتمل";
  const dl = $("#download-btn");
  dl.href = project.video_url;
  dl.setAttribute("download", `${project.id}.mp4`);
  dl.classList.remove("hidden");

  // Badges showing exact multi-engine combination
  const eng = project.engines_used || {};
  const badges = [];
  if (eng.script) badges.push(`سيناريو: ${eng.script}`);
  if (eng.voice?.length) badges.push(`صوت: ${eng.voice.join("، ")}`);
  if (eng.visual?.length) badges.push(`فيديو: ${eng.visual.join("، ")}`);
  if (project.fallback_count > 0) {
    badges.push(`تم التبديل التلقائي (${project.fallback_count})`);
  }
  $("#stage-badges").innerHTML = badges
    .map((b, i) => `<span class="meta-chip ${i === 1 ? "accent" : ""}">${escapeHtml(b)}</span>`)
    .join("");

  // Timeline tracks
  $("#timeline-empty").classList.add("hidden");
  $("#timeline-tracks").classList.remove("hidden");
  $("#timeline-timecode").textContent = fmtTime(project.duration || 0);

  const scenes = project.script?.scenes || [];
  const totalDur = scenes.reduce((acc, s) => acc + (Number(s.audio_duration) || 4), 0) || 1;

  $("#track-visuals").innerHTML = scenes
    .map((sc, i) => {
      const grow = Math.max(15, ((Number(sc.audio_duration) || 4) / totalDur) * 100);
      return `
        <div class="clip-visual ${i === 0 ? "selected" : ""}" data-idx="${i}" style="flex:${grow}" title="${escapeHtml(sc.title)} — ${escapeHtml(sc.visual_provider || "")}">
          <img src="${escapeHtml(sc.preview_image_url || project.thumbnail_url || "")}" alt="${escapeHtml(sc.title)}" />
          <span>${escapeHtml(sc.title)}</span>
        </div>
      `;
    })
    .join("");

  $("#track-audio").innerHTML = scenes
    .map((sc, i) => {
      const grow = Math.max(15, ((Number(sc.audio_duration) || 4) / totalDur) * 100);
      return `
        <div class="clip-audio ${i === 0 ? "selected" : ""}" data-idx="${i}" style="flex:${grow}">
          <strong>${escapeHtml(sc.audio_provider || "صوت")}</strong>
          <small>${fmtTime(sc.audio_duration || 0)}</small>
        </div>
      `;
    })
    .join("");

  $("#track-music").innerHTML = `
    <div class="clip-music">
      <span>${escapeHtml(eng.music || "بدون موسيقى")}</span>
      <span class="mono">${fmtTime(project.duration || 0)}</span>
    </div>
  `;

  $$("#track-visuals .clip-visual, #track-audio .clip-audio").forEach((el) => {
    el.addEventListener("click", () => selectScene(Number(el.dataset.idx)));
  });

  if (scenes.length) selectScene(0);

  // Fallback events log
  const logList = $("#fallback-log-list");
  logList.innerHTML = "";
  if ((project.fallback_events || []).length) {
    $("#fallback-log-box").classList.remove("hidden");
    project.fallback_events.forEach(appendFallbackEvent);
  } else {
    $("#fallback-log-box").classList.add("hidden");
  }
}

function selectScene(index) {
  const scenes = state.currentProject?.script?.scenes || [];
  const sc = scenes[index];
  if (!sc) return;
  state.selectedSceneIndex = index;

  $$("#track-visuals .clip-visual").forEach((el) => el.classList.toggle("selected", Number(el.dataset.idx) === index));
  $$("#track-audio .clip-audio").forEach((el) => el.classList.toggle("selected", Number(el.dataset.idx) === index));

  $("#scene-inspector").classList.remove("hidden");
  $("#insp-title").textContent = `مشهد ${sc.index}: ${sc.title}`;
  $("#insp-voice-engine").textContent = `الصوت: ${sc.audio_provider || "—"}`;
  $("#insp-visual-engine").textContent = `المرئيات: ${sc.visual_provider || "—"}`;
  $("#insp-duration").textContent = fmtTime(sc.audio_duration || 0);
  $("#insp-narration").textContent = sc.narration;

  const btn = $("#insp-play-audio");
  btn.onclick = () => {
    if (!sc.audio_url) return;
    const audio = $("#scene-audio-player");
    audio.src = sc.audio_url;
    audio.play().catch(() => showToast("تعذّر تشغيل المقطع الصوتي"));
  };
}

// ── Streaming Ad Generation (SSE) ──────────────────────────────────────────
async function handleGenerate(e) {
  e.preventDefault();
  if (state.isGenerating) return;

  const idea = $("#idea-input").value.trim();
  if (idea.length < 4) {
    showToast("اكتب فكرة الإعلان أولاً (4 أحرف على الأقل)");
    return;
  }

  state.isGenerating = true;
  const btn = $("#generate-btn");
  btn.disabled = true;
  btn.querySelector(".cta-label").textContent = "جارٍ الإنتاج…";
  $("#fallback-log-list").innerHTML = "";
  $("#fallback-log-box").classList.remove("hidden");
  $("#download-btn").classList.add("hidden");
  $("#stage-badges").innerHTML = "";
  $("#stage-title").textContent = "جارٍ إنتاج الإعلان الجديد…";
  applyMonitorRatio(state.ratio);
  setRenderProgress("script", 4, "بدء الاتصال بمحركات الاستوديو…");

  const payload = {
    idea,
    brand_name: $("#brand-input").value.trim(),
    cta_text: $("#cta-input").value.trim(),
    style: state.style,
    aspect_ratio: state.ratio,
    dialect: $("#dialect-select").value,
    duration_seconds: Number($("#duration-select").value) || 22,
    auto_fallback: $("#opt-fallback").checked,
    preferred_script_provider: $("#pref-script").value || null,
    preferred_voice_provider: $("#pref-voice").value || null,
    preferred_visual_provider: $("#pref-visual").value || null,
    include_music: $("#opt-music").checked,
    include_captions: $("#opt-captions").checked,
  };

  try {
    const resp = await fetch("/api/generate/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok || !resp.body) {
      throw new Error(`HTTP ${resp.status}`);
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";

      for (const chunk of parts) {
        const line = chunk.trim();
        if (!line.startsWith("data:")) continue;
        const jsonStr = line.slice(5).trim();
        if (!jsonStr) continue;
        const evt = JSON.parse(jsonStr);

        if (evt.type === "progress") {
          setRenderProgress(evt.stage, evt.percent, evt.message);
          if (evt.project) {
            loadProjectIntoStage(evt.project);
            await loadProjects(false);
            showToast("تم إنتاج الإعلان الكامل بنجاح");
          }
        } else if (evt.type === "fallback" && evt.event) {
          appendFallbackEvent(evt.event);
        } else if (evt.type === "error") {
          throw new Error(evt.message || "فشل الإنتاج");
        }
      }
    }
  } catch (err) {
    setRenderProgress("script", 0, `تعذّر الإكمال: ${err.message}`);
    showToast(`خطأ أثناء الإنتاج: ${err.message}`);
  } finally {
    state.isGenerating = false;
    btn.disabled = false;
    btn.querySelector(".cta-label").textContent = "إنتاج الإعلان الكامل";
  }
}

// ── Projects Library ───────────────────────────────────────────────────────
async function loadProjects(render = true) {
  try {
    const resp = await fetch("/api/projects");
    const data = await resp.json();
    state.projects = data.projects || [];
    $("#library-count").textContent = String(state.projects.length);
    if (render) renderLibrary();
  } catch (err) {
    console.error(err);
  }
}

function renderLibrary() {
  const grid = $("#library-grid");
  if (!state.projects.length) {
    grid.innerHTML = `<div class="timeline-empty" style="grid-column:1/-1">لا توجد إعلانات محفوظة بعد. ابدأ بكتابة فكرتك الأولى في الاستوديو.</div>`;
    return;
  }

  grid.innerHTML = state.projects
    .map((p) => {
      const eng = p.engines_used || {};
      const voiceLabel = (eng.voice || []).join("، ") || "—";
      const visLabel = (eng.visual || []).join("، ") || "—";
      return `
        <article class="project-card">
          <div class="project-thumb" data-open="${escapeHtml(p.id)}">
            <img src="${escapeHtml(p.thumbnail_url || "/static/assets/luxury_perfume.jpg")}" alt="${escapeHtml(p.title)}" />
            <span class="project-duration">${fmtTime(p.duration || 0)}</span>
          </div>
          <div class="project-body">
            <h3>${escapeHtml(p.title)}</h3>
            <div class="project-engines">
              <span class="meta-chip accent">${escapeHtml(voiceLabel)}</span>
              <span class="meta-chip">${escapeHtml(visLabel)}</span>
              <span class="meta-chip mono">${escapeHtml(p.aspect_ratio || "9:16")}</span>
            </div>
            <div class="project-actions">
              <button type="button" class="secondary-btn" data-open="${escapeHtml(p.id)}">فتح</button>
              <a class="secondary-btn" href="${escapeHtml(p.video_url)}" download="${escapeHtml(p.id)}.mp4">تحميل</a>
              <button type="button" class="danger-btn" data-del="${escapeHtml(p.id)}">حذف</button>
            </div>
          </div>
        </article>
      `;
    })
    .join("");

  grid.querySelectorAll("[data-open]").forEach((el) => {
    el.addEventListener("click", () => {
      const proj = state.projects.find((x) => x.id === el.dataset.open);
      if (proj) {
        loadProjectIntoStage(proj);
        switchView("studio");
      }
    });
  });

  grid.querySelectorAll("[data-del]").forEach((el) => {
    el.addEventListener("click", async () => {
      const id = el.dataset.del;
      await fetch(`/api/projects/${encodeURIComponent(id)}`, { method: "DELETE" });
      showToast("تم حذف الإعلان");
      loadProjects(true);
    });
  });
}

// ── Engines & Smart Fallback Router ────────────────────────────────────────
async function loadEngines() {
  try {
    const resp = await fetch("/api/engines");
    const data = await resp.json();
    state.enginesData = data;
    syncRouterStatusUI(data.auto_fallback);
    populateEngineSelectors(data.catalog);
    renderEnginesView(data);
  } catch (err) {
    console.error(err);
  }
}

function syncRouterStatusUI(enabled) {
  const btn = $("#router-status-btn");
  const label = $("#router-status-label");
  btn.classList.toggle("off", !enabled);
  label.textContent = enabled ? "التبديل الذكي مفعّل" : "التبديل الذكي متوقف";
  $("#global-fallback-toggle").checked = Boolean(enabled);
}

function populateEngineSelectors(catalog) {
  const map = [
    ["#pref-script", catalog.script || []],
    ["#pref-voice", catalog.voice || []],
    ["#pref-visual", catalog.visual || []],
  ];
  map.forEach(([sel, list]) => {
    const el = $(sel);
    if (!el) return;
    const prev = el.value;
    el.innerHTML =
      `<option value="">تلقائي حسب الأولوية</option>` +
      list.map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)} — ${escapeHtml(p.status_ar)}</option>`).join("");
    if (prev) el.value = prev;
  });
}

async function saveSettings(patch, toastMsg) {
  const resp = await fetch("/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  const data = await resp.json();
  state.enginesData = data;
  syncRouterStatusUI(data.auto_fallback);
  populateEngineSelectors(data.catalog);
  renderEnginesView(data);
  if (toastMsg) showToast(toastMsg);
}

function renderEnginesView(data) {
  const grid = $("#engines-grid");
  const stages = ["voice", "script", "visual", "music"];
  grid.innerHTML = stages
    .map((stage) => {
      const list = data.catalog[stage] || [];
      const countLabel = list.length === 1 ? "محرك واحد" : list.length === 2 ? "محركان" : `${list.length} محركات`;
      return `
        <div class="stage-engine-card">
          <h3>
            <span>${STAGE_LABELS[stage]}</span>
            <span class="meta-chip">${countLabel}</span>
          </h3>
          <div class="stage-engine-list">
            ${list
              .map(
                (p, idx) => `
                <div class="engine-item">
                  <div class="engine-item-top">
                    <div>
                      <span class="engine-rank">#${idx + 1}</span>
                      <span class="engine-name">${escapeHtml(p.name)}</span>
                    </div>
                    <span class="engine-status ${escapeHtml(p.status)}">${escapeHtml(p.status_ar)}</span>
                  </div>
                  <p class="engine-desc">${escapeHtml(p.description_ar)}</p>
                  <div class="engine-controls">
                    <div class="order-btns">
                      <button type="button" data-move="up" data-stage="${stage}" data-id="${escapeHtml(p.id)}" ${idx === 0 ? "disabled" : ""} title="رفع الأولوية">↑</button>
                      <button type="button" data-move="down" data-stage="${stage}" data-id="${escapeHtml(p.id)}" ${idx === list.length - 1 ? "disabled" : ""} title="خفض الأولوية">↓</button>
                    </div>
                    <button type="button" class="sim-btn ${p.simulated_exhausted ? "active" : ""}" data-sim="${escapeHtml(p.id)}">
                      ${p.simulated_exhausted ? "إلغاء محاكاة النفاد" : "محاكاة نفاد الرصيد"}
                    </button>
                  </div>
                </div>
              `
              )
              .join("")}
          </div>
        </div>
      `;
    })
    .join("");

  // Priority reorder handlers
  grid.querySelectorAll("[data-move]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const stage = btn.dataset.stage;
      const id = btn.dataset.id;
      const dir = btn.dataset.move;
      const currentOrder = (data.catalog[stage] || []).map((x) => x.id);
      const i = currentOrder.indexOf(id);
      if (i === -1) return;
      const j = dir === "up" ? i - 1 : i + 1;
      if (j < 0 || j >= currentOrder.length) return;
      [currentOrder[i], currentOrder[j]] = [currentOrder[j], currentOrder[i]];
      saveSettings({ priorities: { [stage]: currentOrder } }, "تم تحديث ترتيب الأولوية");
    });
  });

  // Quota exhaustion simulator handlers
  grid.querySelectorAll("[data-sim]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.sim;
      const cur = new Set(data.simulated_exhausted || []);
      if (cur.has(id)) {
        cur.delete(id);
        saveSettings({ simulated_exhausted: Array.from(cur) }, "تم استعادة المحرك");
      } else {
        cur.add(id);
        saveSettings({ simulated_exhausted: Array.from(cur) }, "تمت محاكاة نفاد الرصيد (429)");
      }
    });
  });

  // API Keys Vault
  const keysGrid = $("#keys-grid");
  keysGrid.innerHTML = (data.keys || [])
    .map(
      (k) => `
      <div class="key-card">
        <div class="key-top">
          <span class="key-label">${escapeHtml(k.label)}</span>
          <span class="engine-status ${k.configured ? "ready" : "needs_key"}">
            ${k.configured ? `مضاف (${escapeHtml(k.preview)})` : "غير مضاف"}
          </span>
        </div>
        <div class="key-input-row">
          <input type="password" id="key-in-${escapeHtml(k.id)}" placeholder="${escapeHtml(k.env)}" autocomplete="off" />
          <button type="button" class="secondary-btn" data-save-key="${escapeHtml(k.id)}">حفظ</button>
          ${k.configured ? `<button type="button" class="danger-btn" data-clear-key="${escapeHtml(k.id)}">مسح</button>` : ""}
        </div>
      </div>
    `
    )
    .join("");

  keysGrid.querySelectorAll("[data-save-key]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.saveKey;
      const val = $(`#key-in-${id}`).value.trim();
      if (!val) {
        showToast("أدخل مفتاح API أولاً");
        return;
      }
      saveSettings({ api_keys: { [id]: val } }, "تم حفظ المفتاح محلياً");
    });
  });

  keysGrid.querySelectorAll("[data-clear-key]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.clearKey;
      saveSettings({ clear_keys: [id] }, "تم مسح المفتاح");
    });
  });
}

// ── Init Wiring ────────────────────────────────────────────────────────────
function init() {
  $$(".nav-tab").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.view)));
  $("#router-status-btn").addEventListener("click", () => switchView("engines"));
  $("#new-ad-from-lib").addEventListener("click", () => switchView("studio"));

  $$(".ratio-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.ratio = btn.dataset.ratio;
      $$(".ratio-btn").forEach((b) => b.classList.toggle("active", b === btn));
      applyMonitorRatio(state.ratio);
    });
  });

  $$(".style-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.style = btn.dataset.style;
      $$(".style-btn").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  $$(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      $("#idea-input").value = chip.dataset.idea;
      $("#brand-input").value = chip.dataset.brand || "";
      if (chip.dataset.style) {
        state.style = chip.dataset.style;
        $$(".style-btn").forEach((b) => b.classList.toggle("active", b.dataset.style === state.style));
      }
      if (chip.dataset.dialect) {
        $("#dialect-select").value = chip.dataset.dialect;
      }
    });
  });

  let presetIdx = 0;
  $("#surprise-btn").addEventListener("click", () => {
    const p = IDEA_PRESETS[presetIdx % IDEA_PRESETS.length];
    presetIdx++;
    $("#idea-input").value = p.idea;
    $("#brand-input").value = p.brand;
    $("#cta-input").value = p.cta;
    state.style = p.style;
    $$(".style-btn").forEach((b) => b.classList.toggle("active", b.dataset.style === state.style));
    $("#dialect-select").value = p.dialect;
  });

  $("#global-fallback-toggle").addEventListener("change", (e) => {
    const val = e.target.checked;
    $("#opt-fallback").checked = val;
    saveSettings({ auto_fallback: val }, val ? "تم تفعيل التبديل التلقائي" : "تم إيقاف التبديل التلقائي");
  });

  $("#ad-form").addEventListener("submit", handleGenerate);

  startShowcaseCycle();
  loadEngines();
  loadProjects(false);
}

document.addEventListener("DOMContentLoaded", init);
