"use strict";

const $ = (id) => document.getElementById(id);
const STORAGE_KEY = "afr:ingredients";
const QUICK = ["rice", "tomato", "onion", "chicken", "plantain", "beans", "palm oil", "spinach", "yam", "egg", "beef", "okra"];

const state = {
  ingredients: loadSaved(),
  lastResults: [],
  aiEnabled: false,
  busy: false,
};

// Build DOM nodes safely: text is always set with textContent, never parsed as HTML.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const child of children.flat()) {
    if (child !== null && child !== undefined) node.append(child instanceof Node ? child : String(child));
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
  let added = 0;
  for (const p of parts) {
    if (state.ingredients.length >= 20) { setStatus("You can add up to 20 ingredients.", true); break; }
    if (!state.ingredients.includes(p) && p.length <= 60) { state.ingredients.push(p); added++; }
  }
  if (added) { save(); renderChips(); setStatus(""); }
}

function removeIngredient(name) {
  state.ingredients = state.ingredients.filter((x) => x !== name);
  save();
  renderChips();
}

function renderChips() {
  const list = $("chips");
  list.replaceChildren(
    ...state.ingredients.map((name) =>
      el("li", { class: "chip" }, name,
        el("button", { type: "button", "aria-label": `Remove ${name}`, onclick: () => removeIngredient(name), text: "×" })))
  );
  $("quickAdd").replaceChildren(
    ...QUICK.filter((q) => !state.ingredients.includes(q)).slice(0, 8).map((q) =>
      el("button", { type: "button", onclick: () => addIngredients(q), text: `+ ${q}` }))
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
  if (!res.ok) throw new Error(data.error || `The server returned ${res.status}. Please try again.`);
  return data;
}

function setStatus(message, isError = false, loading = false) {
  const s = $("status");
  s.className = "status" + (isError ? " error" : "");
  s.replaceChildren(...(loading ? [el("span", { class: "spinner", "aria-hidden": "true" })] : []), message);
}

function fillSelect(id, pairs, label = (v) => v) {
  const select = $(id);
  for (const [value, count] of pairs) select.append(el("option", { value, text: `${label(value)} (${count})` }));
}

async function loadMeta() {
  try {
    const meta = await api("/api/meta");
    $("recipeCount").textContent = meta.count.toLocaleString();
    $("ingredientOptions").replaceChildren(...meta.ingredients.map((i) => el("option", { value: i })));
    fillSelect("region", meta.regions);
    fillSelect("country", meta.countries);
    fillSelect("course", meta.courses);
    fillSelect("diet", meta.diets, (d) => d[0].toUpperCase() + d.slice(1));
    $("dataNote").textContent = `${meta.count} recipes, updated ${meta.generated}.`;
    $("sources").replaceChildren(...meta.sources.map((s) => el("li", { text: `${s.site} · ${s.recipes}` })));
    state.aiEnabled = meta.ai_enabled;
  } catch (e) {
    setStatus("Couldn't reach the server. If it was asleep it should wake up within a minute; try refreshing.", true);
  }
}

// ---------------------------------------------------------------- search
function query() {
  const maxMissing = $("maxMissing").value;
  return {
    ingredients: state.ingredients,
    craving: $("craving").value.trim(),
    region: $("region").value || null,
    country: $("country").value || null,
    course: $("course").value || null,
    diet: $("diet").value || null,
    max_missing: maxMissing === "" ? null : Number(maxMissing),
    limit: 9,
  };
}

async function search(event) {
  event?.preventDefault();
  const pending = $("ingredientInput").value.trim();
  if (pending) { addIngredients(pending); $("ingredientInput").value = ""; }
  const q = query();
  if (!q.ingredients.length && !q.craving) {
    setStatus("Add at least one ingredient, or describe what you feel like eating.", true);
    $("ingredientInput").focus();
    return;
  }
  if (state.busy) return;
  state.busy = true;
  $("searchButton").disabled = true;
  setStatus("Finding dishes…", false, true);
  try {
    const data = await api("/api/recommend", q);
    state.lastResults = data.results;
    renderResults(data);
  } catch (e) {
    setStatus(e.message, true);
  } finally {
    state.busy = false;
    $("searchButton").disabled = false;
  }
}

function renderResults(data) {
  const box = $("results");
  const notes = [];
  if (data.unrecognised?.length) notes.push(`We don't know "${data.unrecognised.join('", "')}" yet, so it only counts as an exact word match.`);
  if (!data.results.length) {
    box.replaceChildren(el("p", { class: "empty", text: "No dishes matched. Try fewer filters, a broader ingredient like \"chicken\" instead of \"chicken thighs\", or add what you're craving." }));
    setStatus(notes.join(" "));
    $("aiBox").hidden = true;
    return;
  }
  setStatus(`${data.results.length} dishes, best matches first. ${notes.join(" ")}`);
  box.replaceChildren(...data.results.map(card));
  $("aiOut").replaceChildren();
  $("aiBox").hidden = !state.aiEnabled;
  $("tipsButton").disabled = false;
  box.focus({ preventScroll: true });
  $("status").scrollIntoView({ behavior: "smooth", block: "start" });
}

function group(cls, label, items) {
  if (!items.length) return null;
  return el("div", { class: `group ${cls}` }, el("span", { class: "group-label", text: label }),
    items.map((t) => el("span", { class: "tag", text: t })));
}

function card(r) {
  const node = $("cardTemplate").content.firstElementChild.cloneNode(true);
  node.dataset.id = r.id;
  node.querySelector(".card-title").textContent = r.name;
  const sub = node.querySelector(".card-sub");
  if (r.subtitle) sub.textContent = r.subtitle; else sub.remove();

  node.querySelector(".meter").setAttribute("aria-label", `You have about ${r.match_percent}% of this recipe`);
  node.querySelector(".meter-num").textContent = `${r.match_percent}%`;
  requestAnimationFrame(() => { node.querySelector(".meter-fg").style.strokeDasharray = `${r.match_percent} 100`; });

  const origin = r.country ? `${r.country} · ${r.region}` : r.region;
  node.querySelector(".badges").append(...[
    el("span", { class: "badge origin", text: origin }),
    el("span", { class: "badge", text: r.course }),
    r.total_minutes ? el("span", { class: "badge", text: formatTime(r.total_minutes) }) : null,
    r.servings ? el("span", { class: "badge", text: `serves ${r.servings}` }) : null,
    ...r.diet.slice(0, 1).map((d) => el("span", { class: "badge diet", text: d })),
  ].filter(Boolean));

  node.querySelector(".groups").append(...[
    group("have", "You have", r.have),
    group("swap", "Swap", r.swaps.map((s) => `${s.use} → ${s.need}`)),
    group("need", "To buy", r.missing),
    r.staples.length ? el("p", { class: "pantry", text: `Plus pantry basics: ${r.staples.join(", ")}` }) : null,
  ].filter(Boolean));

  node.querySelector(".ing-list").append(...r.ingredients.map((t) => el("li", { text: t })));

  const link = node.querySelector(".src-link");
  link.href = safeUrl(r.source.url);
  link.textContent = `Full method on ${r.source.site} ↗`;
  const bits = [r.source.author && `Recipe by ${r.source.author}`, r.source.license, r.source.retrieved && `retrieved ${r.source.retrieved}`];
  node.querySelector(".cite").textContent = bits.filter(Boolean).join(" · ");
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
  const top = state.lastResults.slice(0, 3);
  if (!top.length) return;
  const btn = $("tipsButton");
  btn.disabled = true;
  $("aiOut").replaceChildren(el("p", { class: "help" }, el("span", { class: "spinner", "aria-hidden": "true" }), "Asking the cook…"));
  try {
    const data = await api("/api/tips", { ingredients: state.ingredients, recipe_ids: top.map((r) => r.id) });
    const { notes } = data;
    $("aiOut").replaceChildren(
      el("p", { class: "ai-summary", text: notes.summary }),
      el("p", { class: "ai-meta", text: data.cached ? "Saved answer (no new AI call)." : `Generated by ${data.model}.` }),
    );
    for (const tip of notes.recipes || []) {
      const target = document.querySelector(`.card[data-id="${CSS.escape(tip.id)}"] .tip`);
      if (!target) continue;
      target.replaceChildren(...[
        el("p", {}, el("strong", { text: "Why it fits: " }), tip.why),
        tip.substitutions?.length ? el("div", {}, el("strong", { text: "Swaps: " }), el("ul", {}, tip.substitutions.map((s) => el("li", { text: s })))) : null,
        el("p", {}, el("strong", { text: "Tip: " }), tip.tip),
      ].filter(Boolean));
      target.hidden = false;
    }
  } catch (e) {
    $("aiOut").replaceChildren(el("p", { class: "status error", text: e.message }));
    btn.disabled = false;
  }
}

// ---------------------------------------------------------------- wiring
function init() {
  const input = $("ingredientInput");
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      if (input.value.trim()) { addIngredients(input.value); input.value = ""; }
      else search();
    } else if (e.key === "Backspace" && !input.value && state.ingredients.length) {
      removeIngredient(state.ingredients[state.ingredients.length - 1]);
    }
  });
  input.addEventListener("paste", (e) => {
    const text = e.clipboardData?.getData("text") || "";
    if (/[,;\n]/.test(text)) { e.preventDefault(); addIngredients(text); }
  });
  $("addButton").addEventListener("click", () => { addIngredients(input.value); input.value = ""; input.focus(); });
  $("searchForm").addEventListener("submit", search);
  $("clearButton").addEventListener("click", () => {
    state.ingredients = [];
    save();
    renderChips();
    $("craving").value = "";
    $("results").replaceChildren();
    $("aiBox").hidden = true;
    setStatus("");
    input.focus();
  });
  $("tipsButton").addEventListener("click", getTips);
  renderChips();
  loadMeta();
}

document.addEventListener("DOMContentLoaded", init);
