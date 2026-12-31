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
  back: "M15 5l-7 7 7 7", x: "M7 7l10 10M17 7L7 17",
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
  } catch { throw new Error("LiveCrumbs isn't answering. Is it still running?"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. " + (state.own_window ? `Details are in ${state.log}` : "Look in the window LiveCrumbs was started from."));
  return data;
}
const clearErrors = () => document.querySelectorAll(".toast.bad").forEach(t => t.remove());
function toast(text, bad = false) {
  clearErrors();
  const t = h("div", { className: "toast" + (bad ? " bad" : "") }, h("p", {}, text),
    h("button", { ariaLabel: "Dismiss", onclick: () => t.remove() }, icon("x")));
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), bad ? 12000 : 5000);
}
const attempt = async fn => { try { return await fn(); } catch (e) { toast(e.message, true); } };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const clock = t => { t = Math.floor(t || 0); const p = n => String(n).padStart(2, "0");
  return t >= 3600 ? `${Math.floor(t / 3600)}:${p(Math.floor(t / 60) % 60)}:${p(t % 60)}` : `${Math.floor(t / 60)}:${p(t % 60)}`; };
const day = s => new Date(s * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const STAGES = { check: "Checking the link", audio: "Downloading the audio", chat: "Reading the chat", model: "Getting the speech model", transcribe: "Writing down the speech",
  pick: "Choosing the moments", video: "Downloading the clips", render: "Making the clips" };
const ENDS = { queued: "Waiting to start", done: "Done", error: "Stopped by a problem", rejected: "Can't be used", cancelled: "Cancelled" };
const status = j => j.status === "running" ? `${STAGES[j.stage] || "Starting"}, ${Math.round(j.progress * 100)}%` : ENDS[j.status] || j.status;
const active = j => j.status === "running" || j.status === "queued";
const shortName = j => (j.title || j.url).replace(/^https?:\/\/(www\.)?/, "");

function progressLine() {
  const fill = h("i"), el = h("div", { className: "progress", role: "progressbar", ariaValueMin: 0, ariaValueMax: 100 }, fill);
  el.set = (f, label) => { el.ariaValueNow = Math.round(f * 100); el.ariaLabel = label; fill.style.width = f * 100 + "%"; };
  return el;
}
const LAYOUTS = [["blur", "Whole frame", "Nothing is cut off"], ["crop", "Fill the screen", "The sides are cut off"]];
function select(id, label, options, value) {
  const el = h("select", { id, ariaLabel: label, title: label,
    onmousedown: e => { if (e.button) return; e.preventDefault(); const open = el.style.anchorName; el.focus(); if (!open) openMenu(el, label); },
    onkeydown: e => { if (["Enter", " ", "ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); openMenu(el, label); } } },
    options.map(([v, text, hint]) => h("option", { value: v, selected: v === value, "data-hint": hint }, text)));
  return el;
}
// Firefox can't style the list of a <select>, so the page draws its own. The <select> still holds the value.
function openMenu(sel, label) {
  const options = [...sel.options], pictures = options.some(o => o.dataset.hint);
  let at = sel.selectedIndex, typed = "", typedAt = 0;
  const close = () => { if (!menu.isConnected) return; menu.onblur = null; const back = document.activeElement === menu; menu.remove(); sel.style.anchorName = ""; if (back) sel.focus(); };
  const choose = i => { close(); if (i !== sel.selectedIndex) { sel.selectedIndex = i; sel.dispatchEvent(new Event("change", { bubbles: true })); } };
  const go = i => { at = Math.max(0, Math.min(items.length - 1, i)); items.forEach((el, n) => el.classList.toggle("at", n === at)); menu.setAttribute("aria-activedescendant", items[at].id); };
  const items = options.map((o, i) => h("div", { id: `choice-${i}`, role: "option", "aria-selected": String(i === sel.selectedIndex), onclick: () => choose(i), onmousemove: () => i !== at && go(i) },
    pictures && h("span", { className: "sample " + o.value, ariaHidden: "true" }, h("img", { src: "/web/sample.svg", alt: "" }), h("img", { src: "/web/sample.svg", alt: "" }), h("b", {}, "Your captions")),
    h("span", {}, o.text, o.dataset.hint && h("small", {}, o.dataset.hint))));
  const menu = h("div", { className: "menu" + (pictures ? " pictures" : ""), role: "listbox", tabIndex: -1, popover: "manual", "aria-label": label, onmousedown: e => e.preventDefault(), onkeydown: e => {
    if (e.timeStamp - typedAt > 700) typed = "";
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (step) go(at + step);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(items.length - 1);
    else if (e.key === "Enter" || (e.key === " " && !typed)) choose(at);
    else if (e.key === "Escape") close();
    else if (e.key === "Tab") return close();
    else if (e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) {
      typed += e.key.toLowerCase(); typedAt = e.timeStamp;
      const hit = options.findIndex(o => o.text.toLowerCase().startsWith(typed)); if (hit >= 0) go(hit);
    } else return;
    e.preventDefault(); items[at].scrollIntoView({ block: "nearest" });
  } }, items);
  sel.style.anchorName = "--menu"; document.body.append(menu); menu.showPopover(); menu.focus({ preventScroll: true }); menu.onblur = close;
  go(at); items[at].scrollIntoView({ block: "nearest" });
}

// ---------- home: the link and the streams ----------
function home() {
  const url = h("input", { id: "url", type: "text", inputMode: "url", autocomplete: "off", spellcheck: false, placeholder: "youtube.com/watch?v=..." });
  const lang = select("lang", "Spoken language", state.langs.map(l => [l.code, l.name.split(" (")[0]]));
  const count = select("count", "How many clips", Array.from({ length: 15 }, (_, i) => [i + 1, plural(i + 1, "clip")]), state.defaults.count);
  const layout = select("layout", "How the video fits the tall frame", LAYOUTS, state.defaults.layout);
  const extra = h("input", { id: "extra", type: "text", maxLength: 500, ariaLabel: "What Gemini should look for", placeholder: "What to look for (optional)" });
  const go = h("button", { className: "main" }, "Make clips"), news = h("p", { className: "notice news", hidden: true });
  const form = h("form", { className: "maker", onsubmit: e => { e.preventDefault(); attempt(async () => {
    go.disabled = true;
    try {
      const { id } = await api("/jobs", "POST", { url: url.value, lang: lang.value, count: Number(count.value), layout: layout.value, instructions: extra.value });
      url.value = ""; await refresh(); location.hash = `#/stream/${id}`;
    } finally { go.disabled = false; }
  }); } },
    state.notice ? h("p", { className: "notice", role: "alert" }, state.notice) : "", news,
    h("h1", {}, h("label", { htmlFor: "url" }, "Paste a finished live stream")),
    h("div", { className: "linkbox" }, url, go),
    h("div", { className: "options" }, lang, count, layout, state.gemini ? extra : ""),
    h("p", { className: "quiet-text" }, "One hour of video can take about three hours, because all the work is done on your computer. A faster computer finishes sooner."));
  const list = h("div", { className: "streams" }), rows = new Map();
  $main.replaceChildren(form, h("section", { ariaLabel: "Your streams" }, list));
  const update = () => {
    if (state.update && news.hidden) {
      news.append(`LiveCrumbs ${state.update.version} is out. `, h("a", { href: state.update.url, target: "_blank", rel: "noopener" }, "Get the update")); news.hidden = false;
    }
    for (const j of state.jobs) if (!rows.has(j.id)) rows.set(j.id, streamRow());
    const els = state.jobs.map(j => { const r = rows.get(j.id); r.set(j); return r; });
    if (els.some((e, i) => list.children[i] !== e) || list.children.length !== els.length) list.replaceChildren(...els);
  };
  update(); url.focus({ preventScroll: true });
  return { update };
}
function streamRow() {
  const name = h("strong"), info = h("p"), bar = progressLine(), strip = h("div", { className: "strip", ariaHidden: "true" });
  const el = h("a", { className: "stream" }, h("div", {}, name, info), strip, bar);
  let shown = "";
  el.set = j => {
    el.href = `#/stream/${j.id}`; el.dataset.status = j.status; name.textContent = shortName(j);
    info.textContent = `${j.status === "done" ? plural(j.clips, "clip") : status(j)}, ${day(j.created)}`;
    bar.hidden = j.status !== "running"; bar.set(j.progress, status(j));
    if (shown !== j.thumbs.join()) { shown = j.thumbs.join(); strip.replaceChildren(...j.thumbs.slice(0, 6).map(src => h("img", { src, alt: "", loading: "lazy" }))); }
  };
  return el;
}

// ---------- one stream: its clips and captions ----------
async function studio(id) {
  let job = await api(`/jobs/${id}`), clip = job.clips[0], seen = "";
  const key = c => `${id}/${c.id}`, stamp = j => j.status + (Array.isArray(j.clips) ? j.clips.length : j.clips);
  const head = h("div", { className: "head" }), now = h("section", { className: "now" }), stage = h("section", { className: "timeline", ariaLabel: "The whole stream" }), desk = h("div", { className: "desk" });
  const rail = h("div", { className: "rail", role: "group", ariaLabel: "Clips" }), screen = h("div", { className: "screen" }), editor = h("section", { className: "editor", ariaLabel: "Captions" });
  desk.append(rail, screen, editor);
  $main.replaceChildren(head, now, stage, desk);
  let video = null, playhead = null, lineEls = [];

  function drawHead() {
    const act = path => () => attempt(async () => { await api(`/jobs/${id}/${path}`, "POST"); await refresh(); });
    const button = active(job) ? h("button", { onclick: act("cancel") }, "Cancel") : job.status !== "done" || !job.clips.length ? h("button", { onclick: act("retry") }, "Try again") : "";
    head.replaceChildren(h("a", { className: "back", href: "#/", ariaLabel: "Back to your streams" }, icon("back")), h("h1", {}, shortName(job)), button, active(job) ? "" : h("button", { onclick: askDelete }, "Delete"));
  }
  function askDelete() {
    const no = h("button", { onclick: () => box.close() }, "Keep it");
    const yes = h("button", { className: "main", onclick: () => attempt(async () => {
      yes.disabled = no.disabled = true;
      const at = video?.currentTime;
      try {
        if (video) { video.removeAttribute("src"); video.load(); }     // Windows can't delete a video that is open
        await api(`/jobs/${id}`, "DELETE");
        for (const k of [...drafts.keys()]) if (k.startsWith(`${id}/`)) drafts.delete(k);
        await refresh(); location.hash = "#/"; toast("Stream deleted.");
      } catch (e) { drawClip(at); throw e; }
      finally { box.close(); }
    }) }, "Delete");
    const box = h("dialog", { "aria-labelledby": "ask", onclose: () => box.remove() }, h("h1", { id: "ask" }, "Delete this stream?"),
      h("p", {}, "Its clips and downloads are removed from this computer. You can't undo this."), h("div", {}, no, yes));
    document.body.append(box); box.showModal();
  }
  const line = progressLine(), what = h("strong"), detail = h("p"), stay = h("p", {}, state.own_window ? "You can close this window. The work carries on; open LiveCrumbs again to check on it." : "You can close this tab. Keep the window LiveCrumbs was started from open.");
  now.append(what, line, detail, stay);
  function drawNow() {
    now.hidden = job.status === "done"; now.dataset.status = job.status;
    line.hidden = stay.hidden = !active(job); line.set(job.status === "running" ? job.progress : 0, status(job));
    const at = Object.keys(STAGES).indexOf(job.stage) + 1;
    what.textContent = job.status === "running" && at ? `${status(job)} (step ${at} of ${Object.keys(STAGES).length})` : status(job);
    detail.textContent = job.status === "queued" ? "" : job.message || "";
  }
  function drawTimeline() {
    stage.hidden = !(job.duration && job.wave.length && job.clips.length);
    if (stage.hidden) return;
    const pct = t => Math.min(100, t / job.duration * 100) + "%", half = job.duration / job.wave.length / 2;
    const inside = (t, c) => c && t + half > c.start && t - half < c.end;
    const bars = job.wave.map((v, i) => { const t = (i + .5) / job.wave.length * job.duration, b = h("i"); b.style.height = Math.max(6, v * 100) + "%";
      b.className = inside(t, clip) ? "open" : job.clips.some(c => inside(t, c)) ? "used" : ""; return b; });
    const marks = job.clips.map((c, i) => { const m = h("button", { className: "spot", title: `Clip ${i + 1}, ${clock(c.start)}`, ariaLabel: `Clip ${i + 1}, from ${clock(c.start)} to ${clock(c.end)}`,
      ariaPressed: String(c.id === clip?.id), onclick: () => open(c) }); m.style.left = pct(c.start); m.style.width = pct(c.end - c.start); return m; });
    playhead = h("div", { className: "playhead" });
    stage.replaceChildren(h("div", { className: "wave", title: job.wave_kind === "chat" ? "Taller where the chat was busier" : "Taller where more is said" }, bars, playhead, marks));
    movePlayhead();
  }
  const movePlayhead = () => { if (playhead && clip) playhead.style.left = Math.min(100, (clip.start + (video?.currentTime || 0)) / job.duration * 100) + "%"; };
  function drawRail() {
    desk.hidden = !job.clips.length;
    rail.replaceChildren(...job.clips.map((c, i) => h("button", { ariaPressed: String(c.id === clip?.id), ariaLabel: `Clip ${i + 1}, ${clock(c.start)}${drafts.has(key(c)) ? ", unsaved changes" : ""}`, title: clock(c.start), onclick: () => open(c) },
      c.thumb ? h("img", { src: c.thumb, alt: "" }) : String(i + 1), drafts.has(key(c)) ? h("b") : "")));
  }
  function open(c) { clip = c; drawRail(); drawTimeline(); drawClip(); }
  function drawClip(at = 0) {
    if (!clip) return;
    video = h("video", { src: clip.video, poster: clip.thumb || "", controls: true, playsInline: true, preload: "metadata", ontimeupdate: follow, onseeked: follow });
    if (at) video.addEventListener("loadedmetadata", () => { video.currentTime = Math.min(at, video.duration); }, { once: true });
    screen.replaceChildren(video, h("div", { className: "about" }, h("p", {}, `${clock(clip.start)} to ${clock(clip.end)}`),
      h("a", { href: clip.video, download: `${shortName(job).slice(0, 60)} ${clip.id}.mp4` }, "Download")), clip.picker === "offline" ? "" : h("p", { className: "quiet-text" }, clip.reason));
    drawEditor();
  }

  // captions
  const length = () => clip.end - clip.start, saved = () => ({ title: clip.on_clip, rows: clip.rows });
  const data = () => drafts.get(key(clip)) || saved();
  function touch(change) {
    const had = drafts.has(key(clip)), d = drafts.get(key(clip)) || structuredClone(saved());
    change(d);
    const same = JSON.stringify(d) === JSON.stringify(saved());
    same ? drafts.delete(key(clip)) : drafts.set(key(clip), d);
    if (had === same) { drawRail(); savebar(); }
  }
  function drawEditor(focusRow) {
    const d = data();
    lineEls = d.rows.map((r, i) => {
      const num = (k, label) => h("input", { type: "number", step: .1, min: 0, max: length().toFixed(2), value: r[k] ?? "", ariaLabel: `Line ${i + 1} ${label}, seconds`, title: `${label[0].toUpperCase() + label.slice(1)}, in seconds`,
        oninput: e => touch(d => { d.rows[i][k] = e.target.value === "" ? null : Number(e.target.value); }) });
      return h("li", {}, num(0, "start"), h("textarea", { rows: 1, value: r[2], ariaLabel: `Line ${i + 1} text`, spellcheck: false,
          onfocus: () => { if (video.paused && r[0] != null) video.currentTime = Number(r[0]) + .02; },
          onkeydown: e => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); lineEls[i + 1]?.querySelector("textarea").focus(); } },
          oninput: e => touch(d => { d.rows[i][2] = e.target.value; }) }), num(1, "end"),
        h("button", { ariaLabel: `Delete line ${i + 1}`, title: "Delete line", onclick: () => { touch(d => d.rows.splice(i, 1)); drawEditor(Math.min(i, data().rows.length - 1)); } }, icon("x")));
    });
    const add = () => { touch(d => { const s = Math.min(d.rows.at(-1)?.[1] ?? 0, Math.max(0, length() - 1)), r2 = x => Math.round(x * 100) / 100; d.rows.push([r2(s), r2(Math.min(length(), s + 2)), ""]); }); drawEditor(data().rows.length - 1); };
    editor.replaceChildren(h("input", { className: "on-clip", type: "text", maxLength: 120, value: d.title, ariaLabel: "Title on the clip", placeholder: "Add a title", oninput: e => touch(d => { d.title = e.target.value; }) }),
      h("ol", { className: "lines" }, lineEls, h("li", { className: "add" }, h("button", { onclick: add }, "Add a line"))), h("div", { className: "savebar" }));
    savebar(); follow();
    if (focusRow >= 0) lineEls[focusRow]?.querySelector("textarea").focus();
  }
  function savebar(busy = false) {
    editor.querySelector(".savebar").replaceChildren(...(busy ? [h("p", {}, "Making the new video...")] : drafts.has(key(clip)) ? [
      h("button", { className: "main", onclick: save }, "Update video"), h("button", { onclick: () => { drafts.delete(key(clip)); drawRail(); drawEditor(); } }, "Undo changes")] : []));
  }
  async function save() {
    const c = clip, d = structuredClone(data()), at = video.currentTime;
    savebar(true); editor.inert = true; editor.ariaBusy = "true";
    try {
      const fresh = await api(`/jobs/${id}/clips/${c.id}/captions`, "PUT", d);
      drafts.delete(key(c)); job.clips[job.clips.findIndex(x => x.id === c.id)] = fresh;
      if (clip === c) { clip = fresh; drawClip(at); }
      drawRail(); drawTimeline(); toast("Video updated.");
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
    const before = job.status + job.title;
    Object.assign(job, { status: s.status, stage: s.stage, progress: s.progress, message: s.message, title: s.title });
    if (stamp(s) !== seen) {        // a clip was finished, or the job ended
      seen = stamp(s); const fresh = await api(`/jobs/${id}`);
      const old = job.clips; job = fresh; job.clips = fresh.clips.map(c => c.id === clip?.id ? clip : old.find(o => o.id === c.id) || c);
      if (!clip && job.clips.length) { clip = job.clips[0]; drawClip(); }
      drawRail(); drawTimeline();
    }
    if (before !== job.status + job.title) drawHead();
    drawNow();
  } };
}

// ---------- settings: saved as soon as they change ----------
async function settings() {
  const { values: v, gemini_key, key_encrypted } = await api("/settings");
  const row = (id, label, control, hint) => h("div", { className: "row" }, h("label", { htmlFor: id }, label, hint ? h("small", {}, hint) : ""), control);
  const number = (k, label, hint, step = 1) => row(k, label, h("input", { id: k, type: "number", step, value: v[k] }), hint);
  const text = (k, label, hint) => row(k, label, h("input", { id: k, type: "text", value: v[k], spellcheck: false }), hint);
  const pick = (k, label, options, hint) => { const s = select(k, label, options, v[k]); s.removeAttribute("aria-label"); return row(k, label, s, hint); };
  const toggle = (k, label, hint) => row(k, label, h("input", { id: k, type: "checkbox", role: "switch", checked: v[k] }), hint);
  const said = h("span", { className: "said", role: "status" });
  const key = h("input", { id: "gemini_key", type: "password", autocomplete: "off", spellcheck: false, placeholder: gemini_key ? "Paste a new key" : "Paste your key",
    onchange: e => { e.stopPropagation(); if (key.value.trim()) saveKey(key.value); } });
  const saveKey = value => attempt(async () => {
    said.textContent = value ? "Checking the key" : ""; key.disabled = true;
    try { const { warning } = await api("/gemini-key", "PUT", { key: value }); await refresh(); await route(); toast(warning || (value ? "Key saved." : "Key removed."), !!warning); }
    finally { key.disabled = false; said.textContent = ""; }
  });
  const keyRow = row("gemini_key", "Gemini key", h("div", { className: "key" }, key, gemini_key === "saved" && h("button", { type: "button", onclick: () => saveKey("") }, "Remove")),
    gemini_key === "saved" ? "Saved on this computer, " + (key_encrypted ? "encrypted" : "readable only from your account") : gemini_key ? "Using GOOGLE_API_KEY from your system" : h("span", {}, "Sends transcripts to Google. ", h("a", { href: "https://aistudio.google.com/apikey", target: "_blank", rel: "noopener" }, "Get a key")));
  let folder = v.storage_dir;
  const form = h("form", { className: "settings", onsubmit: e => e.preventDefault(), onchange: () => attempt(async () => {
    said.textContent = "";
    const out = { ...v };
    for (const el of form.querySelectorAll("input[id]:not(#gemini_key), select[id]")) out[el.id] = el.type === "checkbox" ? el.checked : el.id === "video_max_height" ? Number(el.value) : el.value;
    await api("/settings", "PUT", out); await refresh(); clearErrors(); said.textContent = "Saved";
    if (out.storage_dir !== folder) { folder = out.storage_dir; toast("Restart the app to use the new folder. Existing clips stay in the old one."); }
  }) }, h("div", { className: "head" }, h("h1", {}, "Settings"), said),
    h("section", {}, number("clip_count", "Clips per stream"), number("clip_min_s", "Shortest clip", "Seconds"), number("clip_max_s", "Longest clip", "Seconds"), pick("layout", "Video in the tall frame", LAYOUTS)),
    h("section", {}, number("caption_size", "Caption size"), number("caption_max_chars", "Letters per caption line"), toggle("show_title", "Show a title on the clip")),
    h("section", {}, pick("llm", "Moments chosen by", [["auto", "Gemini if there is a key"], ["gemini", "Always Gemini"], ["offline", "This computer only"]]), keyRow,
      text("storage_dir", "Folder", "Used after a restart"), toggle("delete_audio_after", "Delete a stream's audio when done")),
    h("details", {}, h("summary", {}, "Technical"), h("section", {}, pick("video_max_height", "Download quality", [[480, "480p"], [720, "720p"], [1080, "1080p"]]), number("cpu_threads", "CPU threads"),
      number("section_pad_s", "Spare video around a clip", "Seconds", .5), number("chat_reaction_lag_s", "Chat reacts after", "Seconds", .5), text("gemini_model", "Gemini model"),
      text("asr_model_override", "Speech model", "Blank picks one per language"), toggle("allow_local_files", "Accept video files from this computer", "For testing"))),
    h("p", { className: "quiet-text" }, "© 2026 Akshay Jose George. Free software under the GPL v3, without warranty. ", h("a", { href: "https://github.com/akshayjg/LiveCrumbs", target: "_blank", rel: "noopener" }, "Code and licence")));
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
    catch (e) { if (mine === turn) { view = null; $main.replaceChildren(h("p", { className: "quiet-text" }, e.message, " ", h("a", { href: "#/" }, "Back to your streams"))); } }
    document.title = (where === "home" ? "" : where === "settings" ? "Settings · " : ($main.querySelector("h1")?.textContent || "") + " · ") + "LiveCrumbs";
    scrollTo(0, 0);
  };
  view = null; clearErrors();
  if (document.startViewTransition && !calm.matches) document.startViewTransition(draw); else await draw();
}
let lost = false;
async function refresh() {
  state = await api("/state");
  await view?.update();
}
let timer;
async function loop() {
  clearTimeout(timer);
  try { await refresh(); if (lost) { lost = false; toast("The app is back."); } }
  catch (e) { if (!lost) { lost = true; toast(e.message, true); } }
  clearTimeout(timer);
  timer = setTimeout(loop, document.hidden ? 60000 : state.jobs.some(active) ? 1500 : 5000);   // hidden: only a sign of life, or the Linux app stops
}
addEventListener("hashchange", route);
addEventListener("visibilitychange", () => { if (!document.hidden) loop(); });
addEventListener("beforeunload", e => { if (drafts.size) e.preventDefault(); });
await refresh().catch(e => toast(e.message, true));
await route();
loop();
