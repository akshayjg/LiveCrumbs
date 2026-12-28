// The LiveCrumbs page. No build step and no outside code: edit this file and reload.
const $main = document.getElementById("main");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
let state = { jobs: [], langs: [], defaults: {}, gemini: false };
let view = null;                    // the open screen: { update(), leave() }
const drafts = new Map();           // unsaved caption edits, "job/clip" -> { title, rows }

// ---------- helpers ----------
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== "list" && k !== "form") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat().filter(k => k != null && k !== false));
  return el;
}
const ICONS = {
  back: "M15 5l-7 7 7 7", x: "M6 6l12 12M18 6L6 18", plus: "M12 5v14M5 12h14", minus: "M5 12h14",
  down: "M12 4v11m0 0l-5-5m5 5l5-5M5 20h14", check: "M5 12.5l4.5 4.5L19 7.5", again: "M20 11a8 8 0 1 0-2.3 6.3M20 5v6h-6",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", ICONS[name]); svg.append(p);
  return svg;
}
async function api(path, method = "GET", body) {
  let r;
  try {
    r = await fetch("/api" + path, { method, headers: body && { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  } catch { throw new Error("The app isn't answering. Is its black window still open?"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. Look in the app's black window.");
  return data;
}
const clearErrors = () => document.querySelectorAll(".toast.bad").forEach(t => t.remove());
function toast(text, bad = false) {
  clearErrors();
  const t = h("div", { className: "toast" + (bad ? " bad" : "") }, h("p", {}, text),
    h("button", { className: "quiet", ariaLabel: "Dismiss", onclick: () => t.remove() }, icon("x")));
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), bad ? 12000 : 5000);
}
const attempt = async fn => { try { return await fn(); } catch (e) { toast(e.message, true); } };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const clock = t => { t = Math.floor(t || 0); const p = n => String(n).padStart(2, "0");
  return t >= 3600 ? `${Math.floor(t / 3600)}:${p(Math.floor(t / 60) % 60)}:${p(t % 60)}` : `${Math.floor(t / 60)}:${p(t % 60)}`; };
const day = s => new Date(s * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const STAGES = { check: "Checking the link", audio: "Downloading the audio", chat: "Reading the chat", transcribe: "Writing down the speech",
  pick: "Choosing the moments", video: "Downloading the clips", render: "Making the clips" };
const ENDS = { queued: "Waiting to start", done: "Done", error: "Stopped by a problem", rejected: "Can't be used", cancelled: "Cancelled" };
const status = j => j.status === "running" ? `${STAGES[j.stage] || "Starting"}, ${Math.round(j.progress * 100)}%` : ENDS[j.status] || j.status;
const active = j => j.status === "running" || j.status === "queued";
const shortName = j => (j.title || j.url).replace(/^https?:\/\/(www\.)?/, "");

const HEIGHTS = [38, 64, 28, 82, 52, 100, 44, 74, 32, 90, 60, 40];
function meter(count = 48) {        // progress as sound bars, like the logo
  const bars = Array.from({ length: count }, (_, i) => { const b = h("i"); b.style.height = HEIGHTS[i % 12] + "%"; return b; });
  const el = h("div", { className: "meter", role: "progressbar", ariaValueMin: 0, ariaValueMax: 100 }, bars);
  el.set = (f, label) => { el.ariaValueNow = Math.round(f * 100); el.ariaLabel = label; bars.forEach((b, i) => b.classList.toggle("on", i < Math.round(f * count))); };
  return el;
}

// ---------- home: the link box and the streams ----------
function choice(name, options, value) {
  return h("div", { className: "choice", role: "radiogroup" }, options.map(([v, label, cls]) =>
    h("label", {}, h("input", { type: "radio", name, value: v, checked: v === value }), cls && h("span", { className: "frame " + cls, ariaHidden: "true" }, h("b")), label)));
}
function stepper(id, value, lo, hi) {
  const input = h("input", { id, type: "number", min: lo, max: hi, value, inputMode: "numeric" });
  const by = d => () => { input.value = Math.min(hi, Math.max(lo, (parseInt(input.value) || lo) + d)); };
  return h("div", { className: "stepper" }, h("button", { type: "button", ariaLabel: "Fewer", onclick: by(-1) }, icon("minus")), input,
    h("button", { type: "button", ariaLabel: "More", onclick: by(1) }, icon("plus")));
}
const LAYOUTS = [["blur", "Whole frame", "whole"], ["crop", "Fill the screen", "fill"]];

function home() {
  const url = h("input", { id: "url", type: "text", inputMode: "url", autocomplete: "off", spellcheck: false, placeholder: "youtube.com/watch?v=..." });
  const lang = h("select", { id: "lang" }, state.langs.map(l => h("option", { value: l.code }, l.name)));
  const extra = h("textarea", { id: "extra", rows: 2, maxLength: 500, placeholder: "Focus on the cooking tips, skip the giveaway" });
  const go = h("button", { className: "main" }, "Make clips");
  const form = h("form", { className: "maker", onsubmit: e => { e.preventDefault(); attempt(async () => {
    go.disabled = true;
    try {
      const { id } = await api("/jobs", "POST", { url: url.value, lang: lang.value, count: parseInt(form.querySelector("#count").value),
        layout: form.querySelector("[name=layout]:checked")?.value, instructions: extra.value });
      url.value = ""; await refresh(); location.hash = `#/stream/${id}`;
    } finally { go.disabled = false; }
  }); } },
    h("h1", {}, h("label", { htmlFor: "url" }, "Paste a finished live stream")),
    h("div", { className: "linkbox" }, url, go),
    h("div", { className: "options" },
      h("div", { className: "field" }, h("label", { htmlFor: "lang" }, "Spoken language"), lang),
      h("div", { className: "field" }, h("label", { htmlFor: "count" }, "Clips"), stepper("count", state.defaults.count, 1, 15)),
      h("div", { className: "field" }, h("span", { className: "label" }, "Video in the tall frame"), choice("layout", LAYOUTS, state.defaults.layout))),
    state.gemini ? h("details", {}, h("summary", {}, "Tell Gemini what to look for"), extra)
      : h("p", { className: "hint" }, "Moments are chosen by chat activity and how much is said. To let Gemini choose, set GOOGLE_API_KEY and restart."));
  const list = h("div", { className: "streams" }), rows = new Map();
  $main.replaceChildren(form, h("section", { className: "library" }, h("h2", {}, "Your streams"), list));
  const update = () => {
    if (!state.jobs.length) return list.replaceChildren(h("p", { className: "empty" }, "Nothing here yet. Your streams and their clips will show up here. One hour of stream takes about three hours on this kind of PC."));
    for (const j of state.jobs) if (!rows.has(j.id)) rows.set(j.id, streamRow());
    const els = state.jobs.map(j => { const r = rows.get(j.id); r.set(j); return r; });
    if (els.some((e, i) => list.children[i] !== e) || list.children.length !== els.length) list.replaceChildren(...els);
  };
  update(); url.focus({ preventScroll: true });
  return { update };
}
function streamRow() {
  const name = h("strong"), info = h("p"), bar = meter(), strip = h("div", { className: "strip", ariaHidden: "true" });
  const el = h("a", { className: "stream" }, h("div", {}, name, info, bar), strip);
  let shown = "";
  el.set = j => {
    el.href = `#/stream/${j.id}`; el.dataset.status = j.status; name.textContent = shortName(j);
    info.textContent = [j.status === "done" ? plural(j.clips, "clip") : status(j), day(j.created)].join(" · ");
    bar.hidden = j.status !== "running"; bar.set(j.progress, status(j));
    if (shown !== j.thumbs.join()) { shown = j.thumbs.join(); strip.replaceChildren(...j.thumbs.slice(0, 7).map(src => h("img", { src, alt: "", loading: "lazy" }))); }
  };
  return el;
}

// ---------- studio: one stream, its clips and captions ----------
async function studio(id) {
  let job = await api(`/jobs/${id}`), clip = job.clips[0], seen = "";
  const key = c => `${id}/${c.id}`, stamp = j => j.status + (Array.isArray(j.clips) ? j.clips.length : j.clips);
  const head = h("div", { className: "studio-head" }), now = h("section", { className: "now" }), stage = h("section", { className: "timeline" }), desk = h("div", { className: "desk" });
  const rail = h("div", { className: "rail", role: "group", ariaLabel: "Clips" }), screen = h("div", { className: "screen" }), editor = h("section", { className: "editor" });
  desk.append(rail, screen, editor);
  $main.replaceChildren(head, now, stage, desk);
  let video = null, playhead = null, lineEls = [];

  function drawHead() {
    const act = path => () => attempt(async () => { await api(`/jobs/${id}/${path}`, "POST"); await refresh(); });
    const button = active(job) ? h("button", { onclick: act("cancel") }, "Cancel") : job.status !== "done" ? h("button", { onclick: act("retry") }, icon("again"), "Try again") : "";
    head.replaceChildren(h("a", { className: "round", href: "#/", ariaLabel: "Back to your streams" }, icon("back")),
      h("div", {}, h("h1", {}, shortName(job)), h("p", {}, [job.status === "done" ? plural(job.clips.length, "clip") : status(job), day(job.created), `job ${id}`].join(" · "))),
      button);
  }
  const bar = meter(96), stay = h("p", { className: "hint" }, "You can close this tab. Keep the app's black window open and the PC on."), steps = h("ol", { className: "steps" }, Object.entries(STAGES).map(([k, t]) => h("li", {}, icon("check"), t))), detail = h("p");
  now.append(bar, detail, steps, stay);
  function drawNow() {
    now.hidden = job.status === "done"; now.dataset.status = job.status;
    bar.hidden = steps.hidden = stay.hidden = !active(job); bar.set(job.status === "running" ? job.progress : 0, status(job));
    detail.textContent = job.message || "";
    const at = Object.keys(STAGES).indexOf(job.stage);
    [...steps.children].forEach((li, i) => { li.className = i < at ? "past" : i === at && job.status === "running" ? "at" : ""; li.ariaCurrent = li.className === "at" ? "step" : null; });
  }
  function drawTimeline() {
    stage.hidden = !(job.duration && job.wave.length);
    if (stage.hidden) return;
    const pct = t => Math.min(100, t / job.duration * 100) + "%";
    const bars = job.wave.map((v, i) => { const t = (i + .5) / job.wave.length * job.duration, b = h("i"), half = job.duration / job.wave.length / 2;
      b.style.height = Math.max(5, v * 100) + "%"; if (job.clips.some(c => t + half > c.start && t - half < c.end)) b.className = "used"; return b; });
    const marks = job.clips.map((c, i) => { const m = h("button", { className: "spot", title: `Clip ${i + 1}, ${clock(c.start)}`, ariaLabel: `Clip ${i + 1}, from ${clock(c.start)} to ${clock(c.end)}`,
      ariaPressed: String(c.id === clip?.id), onclick: () => open(c) }, h("span", {}, String(i + 1))); m.style.left = pct(c.start); m.style.width = pct(c.end - c.start); return m; });
    playhead = h("div", { className: "playhead" });
    stage.replaceChildren(h("div", { className: "wave" }, bars, marks, playhead),
      h("div", { className: "scale" }, h("span", {}, "0:00"), h("span", {}, job.wave_kind === "chat" ? "Chat activity through the stream" : "How much is said through the stream"), h("span", {}, clock(job.duration))));
    movePlayhead();
  }
  const movePlayhead = () => { if (playhead && clip) playhead.style.left = Math.min(100, (clip.start + (video?.currentTime || 0)) / job.duration * 100) + "%"; };
  function drawRail() {
    desk.hidden = !job.clips.length;
    rail.replaceChildren(...job.clips.map((c, i) => h("button", { ariaPressed: String(c.id === clip?.id), ariaLabel: `Clip ${i + 1}, ${clock(c.start)}`, onclick: () => open(c) },
      c.thumb && h("img", { src: c.thumb, alt: "" }), h("span", {}, `${i + 1}`, h("small", {}, clock(c.start))), drafts.has(key(c)) && h("b", { title: "Has unsaved changes" }))));
  }
  function open(c) {
    clip = c; drawRail(); drawTimeline(); drawClip();
  }
  function drawClip(at = 0) {
    if (!clip) return;
    video = h("video", { src: clip.video, poster: clip.thumb || "", controls: true, playsInline: true, preload: "metadata", ontimeupdate: follow, onseeked: follow });
    if (at) video.addEventListener("loadedmetadata", () => { video.currentTime = Math.min(at, video.duration); }, { once: true });
    const facts = [`${clock(clip.start)} to ${clock(clip.end)}`, `${Math.round(clip.end - clip.start)} seconds`, clip.hype > 0 && `chat ${clip.hype.toFixed(1)}x busier`];
    screen.replaceChildren(video, h("div", { className: "about" }, h("p", {}, facts.filter(Boolean).join(" · ")), clip.picker === "offline" ? "" : h("p", {}, clip.reason)),
      h("a", { className: "button", href: clip.video, download: `${shortName(job).slice(0, 60)} ${clip.id}.mp4` }, icon("down"), "Download"));
    drawEditor();
  }

  // captions
  const length = () => clip.end - clip.start;
  const data = () => drafts.get(key(clip)) || { title: clip.on_clip, rows: clip.rows };
  function touch(change) {
    const d = drafts.get(key(clip)) || structuredClone({ title: clip.on_clip, rows: clip.rows });
    change(d);
    const had = drafts.has(key(clip)), same = JSON.stringify(d) === JSON.stringify({ title: clip.on_clip, rows: clip.rows });
    same ? drafts.delete(key(clip)) : drafts.set(key(clip), d);
    if (had === same) { drawRail(); savebar(); }
  }
  function drawEditor(focusRow) {
    const d = data();
    lineEls = d.rows.map((r, i) => {
      const num = (k, label) => h("input", { type: "number", step: .1, min: 0, max: length().toFixed(2), value: r[k] ?? "", ariaLabel: `Line ${i + 1} ${label}, seconds`,
        oninput: e => touch(d => { d.rows[i][k] = e.target.value === "" ? null : Number(e.target.value); }) });
      return h("li", {}, h("div", { className: "times" }, num(0, "start"), num(1, "end")),
        h("textarea", { rows: 1, value: r[2], ariaLabel: `Line ${i + 1} text`, spellcheck: false,
          onfocus: () => { if (video.paused && r[0] != null) video.currentTime = Number(r[0]) + .02; },
          onkeydown: e => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); lineEls[i + 1]?.querySelector("textarea").focus(); } },
          oninput: e => touch(d => { d.rows[i][2] = e.target.value; }) }),
        h("button", { className: "quiet", ariaLabel: `Delete line ${i + 1}`, title: "Delete line", onclick: () => { touch(d => d.rows.splice(i, 1)); drawEditor(Math.min(i, data().rows.length - 1)); } }, icon("x")));
    });
    const add = () => { touch(d => { const s = Math.min(d.rows.at(-1)?.[1] ?? 0, Math.max(0, length() - 1)), r2 = x => Math.round(x * 100) / 100; d.rows.push([r2(s), r2(Math.min(length(), s + 2)), ""]); }); drawEditor(data().rows.length - 1); };
    editor.replaceChildren(h("div", { className: "field" }, h("label", { htmlFor: "on-clip" }, "Title on the clip"),
        h("input", { id: "on-clip", type: "text", maxLength: 120, value: d.title, placeholder: "No title", oninput: e => touch(d => { d.title = e.target.value; }) })),
      h("h2", {}, "Captions"), h("ol", { className: "lines" }, lineEls, h("li", { className: "add" }, h("button", { className: "quiet", onclick: add }, icon("plus"), "Add a line"))), h("div", { className: "savebar" }));
    savebar(); follow();
    if (focusRow >= 0) lineEls[focusRow]?.querySelector("textarea").focus();
  }
  function savebar(busy = false) {
    const el = editor.querySelector(".savebar"), dirty = drafts.has(key(clip));
    el.classList.toggle("open", dirty || busy);
    el.replaceChildren(...(busy ? [h("p", {}, "Making the new video...")] : dirty ? [h("p", {}, "Not in the video yet"),
      h("button", { onclick: () => { drafts.delete(key(clip)); drawRail(); drawEditor(); } }, "Undo changes"), h("button", { className: "main", onclick: save }, "Update video")] : [h("p", {}, "The video has these captions.")]));
  }
  async function save() {
    const c = clip, d = structuredClone(data()), at = video.currentTime;
    savebar(true); editor.inert = true; editor.ariaBusy = "true";
    try {
      const fresh = await api(`/jobs/${id}/clips/${c.id}/captions`, "PUT", d);
      drafts.delete(key(c)); job.clips[job.clips.findIndex(x => x.id === c.id)] = fresh;
      if (clip === c) { clip = fresh; drawClip(at); }
      drawRail(); drawTimeline(); toast("The video has your captions.");
    } catch (e) {
      toast(e.message, true);
      if (clip === c) { savebar(); const bad = lineEls[Number(/^Line (\d+)/.exec(e.message)?.[1]) - 1]; bad?.classList.add("bad"); bad?.scrollIntoView({ block: "nearest" }); }
    } finally { editor.inert = false; editor.ariaBusy = null; }
  }
  function follow() {
    movePlayhead();
    const t = video.currentTime, rows = data().rows;
    lineEls.forEach((el, i) => { const on = t >= rows[i]?.[0] && t < rows[i]?.[1];
      if (on && !el.classList.contains("saying") && !video.paused && !editor.contains(document.activeElement)) el.scrollIntoView({ block: "nearest", behavior: calm.matches ? "auto" : "smooth" });
      el.classList.toggle("saying", on); });
  }
  drawHead(); drawNow(); drawRail(); drawTimeline(); drawClip(); seen = stamp(job);
  return { async update() {
    const s = state.jobs.find(j => j.id === id);
    if (!s) return;
    Object.assign(job, { status: s.status, stage: s.stage, progress: s.progress, message: s.message, title: s.title });
    if (stamp(s) !== seen) {        // a clip was finished, or the job ended
      seen = stamp(s); const fresh = await api(`/jobs/${id}`);
      const old = job.clips; job = fresh; job.clips = fresh.clips.map(c => c.id === clip?.id ? clip : old.find(o => o.id === c.id) || c);
      if (!clip && job.clips.length) { clip = job.clips[0]; drawClip(); }
      drawRail(); drawTimeline();
    }
    drawHead(); drawNow();
  } };
}

// ---------- settings ----------
async function settings() {
  const { values: v, gemini_key } = await api("/settings");
  const text = (k, label, hint) => h("div", { className: "field wide" }, h("label", { htmlFor: k }, label), h("input", { id: k, type: "text", value: v[k], spellcheck: false }), hint && h("p", { className: "hint" }, hint));
  const number = (k, label, step = 1) => h("div", { className: "field" }, h("label", { htmlFor: k }, label), h("input", { id: k, type: "number", step, value: v[k] }));
  const toggle = (k, label) => h("label", { className: "toggle" }, h("input", { id: k, type: "checkbox", role: "switch", checked: v[k] }), h("span"), label);
  const pick = (k, label, options) => h("div", { className: "field wide" }, h("span", { className: "label" }, label), choice(k, options, v[k]));
  const group = (name, ...kids) => h("section", {}, h("h2", {}, name), h("div", { className: "fields" }, kids));
  const form = h("form", { className: "settings", onsubmit: e => { e.preventDefault(); attempt(async () => {
    const out = { ...v };
    for (const el of form.querySelectorAll("input[id]")) out[el.id] = el.type === "checkbox" ? el.checked : el.value;
    for (const el of form.querySelectorAll("input[type=radio]:checked")) out[el.name] = el.name === "video_max_height" ? Number(el.value) : el.value;
    const { restart } = await api("/settings", "PUT", out); await refresh();
    toast(restart ? "Saved. Restart the app to use the new folder. Your existing clips and history stay in the old one." : "Saved. New clips will use these settings.");
  }); } }, h("h1", {}, "Settings"),
    group("New clips", number("clip_count", "Clips per stream"), number("clip_min_s", "Shortest, seconds"), number("clip_max_s", "Longest, seconds"), pick("layout", "Video in the tall frame", LAYOUTS)),
    group("Captions", number("caption_size", "Text size"), number("caption_max_chars", "Most letters per line"), toggle("show_title", "Show a title on the clip")),
    group("Choosing moments", pick("llm", "Who chooses", [["auto", "Gemini if there is a key"], ["gemini", "Always Gemini"], ["offline", "This PC only"]]),
      h("p", { className: "hint wide" }, gemini_key ? "A Gemini key was found." : "No Gemini key found. The app reads it only from the GOOGLE_API_KEY environment variable."), number("chat_reaction_lag_s", "Chat reacts after, seconds", .5)),
    group("Storage", text("storage_dir", "Folder for videos and clips", "Used after a restart. Existing clips and history stay where they are."), toggle("delete_audio_after", "Delete a stream's audio when its clips are done")),
    group("Technical", pick("video_max_height", "Download quality", [[480, "480p"], [720, "720p"], [1080, "1080p"]]), number("cpu_threads", "CPU threads"), number("section_pad_s", "Spare video, seconds", .5),
      text("gemini_model", "Gemini model"), text("asr_model_override", "Speech model", "Leave blank to use the right one for each language."), toggle("allow_local_files", "Accept video files from this PC, for testing")),
    h("div", { className: "settings-save" }, h("button", { className: "main" }, "Save settings")));
  $main.replaceChildren(form);
  return { update() {} };
}

// ---------- moving around, and keeping up to date ----------
let turn = 0;
async function route() {
  const mine = ++turn, m = /^#\/stream\/(\d+)$/.exec(location.hash), where = m ? "stream" : location.hash === "#/settings" ? "settings" : "home";
  document.querySelectorAll("[data-nav]").forEach(a => a.ariaCurrent = a.dataset.nav === where ? "page" : null);
  const draw = async () => {
    try { const v = m ? await studio(Number(m[1])) : where === "settings" ? await settings() : home(); if (mine === turn) view = v; }
    catch (e) { if (mine === turn) { view = null; $main.replaceChildren(h("p", { className: "empty" }, e.message, " ", h("a", { href: "#/" }, "Back to your streams"))); } }
    document.title = (where === "home" ? "" : where === "settings" ? "Settings · " : ($main.querySelector("h1")?.textContent || "") + " · ") + "LiveCrumbs";
    scrollTo(0, 0);
  };
  view = null; clearErrors();
  if (document.startViewTransition && !calm.matches) document.startViewTransition(draw); else await draw();
}
let lost = false;
async function refresh() {
  state = await api("/state");
  document.getElementById("mark").classList.toggle("live", state.jobs.some(j => j.status === "running"));
  await view?.update();
}
async function loop() {
  if (!document.hidden) {
    try { await refresh(); if (lost) { lost = false; toast("The app is back."); } }
    catch (e) { if (!lost) { lost = true; toast(e.message, true); } }
  }
  setTimeout(loop, state.jobs.some(active) ? 1500 : 5000);
}
addEventListener("hashchange", route);
addEventListener("visibilitychange", () => { if (!document.hidden) refresh().catch(() => {}); });
addEventListener("beforeunload", e => { if (drafts.size) e.preventDefault(); });
await refresh().catch(e => toast(e.message, true));
await route();
loop();
