"use strict";

const $ = (id) => document.getElementById(id);
const STORAGE_KEY = "afr:ingredients";
const TOP_N = 4;

const state = { ingredients: loadSaved(), lastResults: [], aiEnabled: false, busy: false };

// Build DOM nodes safely: text is always set with textContent, never parsed as HTML.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined && child !== false) node.append(child);
  }
  return node;
}

function loadSaved() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    return Array.isArray(saved) ? saved.filter((x) => typeof x === "string").slice(0, 20) : [];
  } catch {
    return [];
  }
}

function save() {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state.ingredients)); } catch { /* private mode */ }
}

// ---------------------------------------------------------------- ingredients
function addIngredients(text) {
  const parts = text.split(/[,;\n]+/).map((s) => s.trim().toLowerCase().replace(/\s+/g, " ")).filter(Boolean);
  for (const p of parts) {
    if (state.ingredients.length >= 20) { setStatus("Up to 20 ingredients.", true); break; }
    if (!state.ingredients.includes(p) && p.length <= 60) state.ingredients.push(p);
  }
  save();
  renderChips();
}

function removeIngredient(name) {
  state.ingredients = state.ingredients.filter((x) => x !== name);
  save();
  renderChips();
}

function renderChips() {
  $("chips").replaceChildren(
    ...state.ingredients.map((name) =>
      el("li", { class: "chip" }, name,
        el("button", { type: "button", "aria-label": `Remove ${name}`, onclick: () => removeIngredient(name), text: "×" })))
  );
}

// ---------------------------------------------------------------- API
async function api(path, body) {
  const res = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try { data = await res.json(); } catch { /* non-JSON error page */ }
  if (!res.ok) throw new Error(data.error || `Server error (${res.status}). Please try again.`);
  return data;
}

function setStatus(message, isError = false) {
  const s = $("status");
  s.className = "status" + (isError ? " error" : "");
  s.textContent = message;
}

function fillSelect(id, pairs, label = (v) => v) {
  const select = $(id);
  for (const [value] of pairs) select.append(el("option", { value, text: label(value) }));
}

async function loadMeta() {
  try {
    const meta = await api("/api/meta");
    $("ingredientOptions").replaceChildren(...meta.ingredients.map((i) => el("option", { value: i })));
    fillSelect("region", meta.regions);
    fillSelect("country", meta.countries);
    fillSelect("course", meta.courses);
    fillSelect("diet", meta.diets, (d) => d[0].toUpperCase() + d.slice(1));
    $("sources").textContent =
      `${meta.count} recipes from ${meta.sources.map((s) => s.site).join(", ")}. Each card links to the full method on its source.`;
    state.aiEnabled = meta.ai_enabled;
  } catch {
    setStatus("Couldn't reach the server. If it was asleep, refresh in a minute.", true);
  }
}

// ---------------------------------------------------------------- search
async function search(event) {
  event?.preventDefault();
  const input = $("ingredientInput");
  if (input.value.trim()) { addIngredients(input.value); input.value = ""; }
  if (!state.ingredients.length) {
    setStatus("Add at least one ingredient.", true);
    input.focus();
    return;
  }
  if (state.busy) return;
  state.busy = true;
  $("searchButton").disabled = true;
  setStatus("Searching…");
  const maxMissing = $("maxMissing").value;
  try {
    const data = await api("/api/recommend", {
      ingredients: state.ingredients,
      region: $("region").value || null,
      country: $("country").value || null,
      course: $("course").value || null,
      diet: $("diet").value || null,
      max_missing: maxMissing === "" ? null : Number(maxMissing),
      limit: TOP_N,
    });
    state.lastResults = data.results;
    render(data);
  } catch (e) {
    setStatus(e.message, true);
  } finally {
    state.busy = false;
    $("searchButton").disabled = false;
  }
}

function render(data) {
  const box = $("results");
  $("aiOut").textContent = "";
  if (!data.results.length) {
    box.replaceChildren(el("p", { class: "empty", text: "No matches. Try fewer filters or a broader ingredient." }));
    setStatus("");
    $("aiBox").hidden = true;
    return;
  }
  const avoiding = data.avoiding?.length
    ? ` Leaving out dishes that list ${data.avoiding.join(", ")}. Always check the full recipe if you have an allergy.` : "";
  const unknown = data.unrecognised?.length ? ` Not recognised: ${data.unrecognised.join(", ")}.` : "";
  setStatus(`Top ${data.results.length} matches.${avoiding}${unknown}`);
  box.replaceChildren(...data.results.map(card));
  $("aiBox").hidden = !state.aiEnabled;
  $("tipsButton").disabled = false;
}

function card(r) {
  const node = $("cardTemplate").content.firstElementChild.cloneNode(true);
  node.dataset.id = r.id;
  node.querySelector(".card-title").textContent = r.name;
  node.querySelector(".meta").textContent = [
    r.country || r.region,
    r.total_minutes ? formatTime(r.total_minutes) : null,
    `${r.match_percent}% match`,
  ].filter(Boolean).join(" · ");

  const row = (label, items) => items.length ? [el("dt", { text: label }), el("dd", { text: items.join(", ") })] : [];
  node.querySelector(".lists").append(
    ...row("Have", r.have),
    ...row("Swap", r.swaps.map((s) => `${s.use} for ${s.need}`)),
    ...row("Need", r.missing),
  );

  node.querySelector(".ing-list").append(...r.ingredients.map((t) => el("li", { text: t })));
  const link = node.querySelector(".src-link");
  link.href = safeUrl(r.source.url);
  link.textContent = `Full recipe · ${r.source.site} ↗`;
  if (r.source.author) link.title = `By ${r.source.author}${r.source.license ? ` (${r.source.license})` : ""}`;
  return node;
}

function safeUrl(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : "#";
  } catch { return "#"; }
}

function formatTime(min) {
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

// ---------------------------------------------------------------- AI tips
async function getTips() {
  const top = state.lastResults.slice(0, TOP_N);
  if (!top.length) return;
  const btn = $("tipsButton");
  btn.disabled = true;
  $("aiOut").textContent = "Thinking…";
  try {
    const { notes } = await api("/api/tips", { ingredients: state.ingredients, recipe_ids: top.map((r) => r.id), diet: $("diet").value || null });
    $("aiOut").textContent = `${notes.summary} (AI-generated; double-check before cooking.)`;
    for (const tip of notes.recipes || []) {
      const target = document.querySelector(`.card[data-id="${CSS.escape(tip.id)}"] .tip`);
      if (!target) continue;
      target.replaceChildren(
        el("p", { text: tip.tip }),
        tip.substitutions?.length ? el("p", { text: `Swaps: ${tip.substitutions.join("; ")}` }) : null,
      );
      target.hidden = false;
    }
  } catch (e) {
    $("aiOut").textContent = e.message;
    btn.disabled = false;
  }
}

// ---------------------------------------------------------------- wiring
function init() {
  const input = $("ingredientInput");
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && input.value.trim()) {
      e.preventDefault();
      addIngredients(input.value);
      input.value = "";
    } else if (e.key === "Backspace" && !input.value && state.ingredients.length) {
      removeIngredient(state.ingredients[state.ingredients.length - 1]);
    }
  });
  input.addEventListener("paste", (e) => {
    const text = e.clipboardData?.getData("text") || "";
    if (/[,;\n]/.test(text)) { e.preventDefault(); addIngredients(text); }
  });
  $("searchForm").addEventListener("submit", search);
  $("tipsButton").addEventListener("click", getTips);
  renderChips();
  loadMeta();
}

document.addEventListener("DOMContentLoaded", init);
