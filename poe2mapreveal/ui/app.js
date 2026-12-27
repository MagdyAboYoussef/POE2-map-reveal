// The window's behaviour. Python does the work (poe2mapreveal/app.py); this shows it.
"use strict";

const $ = id => document.getElementById(id);
const ICONS = {
  map: "M9 4 3 6.5v13.5l6-2.5 6 2.5 6-2.5V4l-6 2.5L9 4ZM9 4v13.5M15 6.5V20",
  atlas: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18M12 3c2.6 2.5 3.9 5.500 3.900 9s-1.300 6.500-3.900 9c-2.600-2.500-3.900-5.500-3.900-9S9.400 5.500 12 3Z",
  delirium: "M3 8.500c2-1.700 4-1.700 6 0s4 1.700 6 0 4-1.700 6 0M3 13c2-1.700 4-1.700 6 0s4 1.700 6 0 4-1.700 6 0M6 17.500c1.500-1.200 3-1.200 4.500 0s3 1.200 4.500 0 2-1.100 3-.9",
  zoom: "M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5M4 4l5.500 5.500M20 4l-5.500 5.500M4 20l5.500-5.500M20 20l-5.500-5.500",
  elite: "M12 3a8 8 0 0 0-8 8c0 2.500 1.100 4.500 3 5.800V20a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1v-3.200c1.900-1.300 3-3.300 3-5.800a8 8 0 0 0-8-8ZM9 10.300a1.400 1.400 0 1 0 0 2.800 1.400 1.400 0 0 0 0-2.800ZM15 10.300a1.400 1.400 0 1 0 0 2.800 1.400 1.400 0 0 0 0-2.800ZM10.300 21v-2.500M13.700 21v-2.500",
  life: "M12 20.500s-8-4.700-8-10.400A4.400 4.400 0 0 1 12 7.600a4.400 4.400 0 0 1 8 2.500c0 5.700-8 10.400-8 10.400ZM7.500 12.500h2.300l1.300-2.300 1.800 4.200 1.300-1.900h2.300",
  content: "M4 10a4 4 0 0 1 4-4h8a4 4 0 0 1 4 4v9H4v-9ZM4 12.5h6M14 12.5h6M10 10.5h4v4h-4v-4Z",
  far: "M12 21s-6.500-5.600-6.500-10.500a6.500 6.500 0 0 1 13 0C18.500 15.400 12 21 12 21ZM12 8.200a2.300 2.300 0 1 0 0 4.600 2.300 2.300 0 0 0 0-4.600Z",
};
const SHOW = { map: v => `${Math.round(v * 100)}% brightness`, zoom: v => `${v.toFixed(1)}× distance`, elite: v => `${v} updates/s` };
const BEST = { map: "12%", zoom: "2.4×", elite: "15/s" };          // the line under each slider
let api, features = [], chosen = new Set(), values = {}, status = { on: [], values: {}, problems: {} }, folder = "", busy = true, checked = false, notice = null;

const tile = id => document.querySelector(`.tile[data-id="${id}"]`);
const wanted = () => features.map(f => f.id).filter(id => chosen.has(id) && !status.problems[id]);
const choices = () => Object.fromEntries(wanted().map(id => [id, values[id] ?? null]));      // what Python gets
const changes = () => features.filter(f => wanted().includes(f.id) !== status.on.includes(f.id)
  || wanted().includes(f.id) && f.setting && values[f.id] !== status.values[f.id]).length;

function build() {
  $("tiles").replaceChildren(...features.map(f => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "tile"; b.dataset.id = f.id; b.setAttribute("role", "switch");
    b.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICONS[f.id]}"/></svg>
      <span class="switch" aria-hidden="true"></span><span class="about"><strong></strong><span></span></span>`;
    b.querySelector("strong").textContent = f.title;
    const follow = e => {
      const box = b.getBoundingClientRect();
      b.style.setProperty("--x", `${e.clientX - box.left}px`); b.style.setProperty("--y", `${e.clientY - box.top}px`);
    };
    b.onpointermove = follow;
    b.onclick = e => {
      if (e.detail) follow(e);                                      // 0 means the keyboard was used
      if (!chosen.delete(f.id)) chosen.add(f.id);
      notice = null; refresh();
    };
    const cell = document.createElement("div");
    cell.className = "cell"; cell.append(b);
    if (f.setting) { b.classList.add("tunable"); cell.append(slider(f)); }
    return cell;
  }));
}

function slider({ id, title, setting }) {
  const box = document.createElement("div"), input = document.createElement("input");
  box.className = "tune"; box.dataset.tune = id;
  Object.assign(input, { type: "range", min: setting.low, max: setting.high, step: setting.step });
  input.setAttribute("aria-label", `${title}: ${setting.label}`);
  input.oninput = () => { values[id] = input.valueAsNumber; notice = null; refresh(); };
  const best = document.createElement("small");
  best.textContent = `Recommended: ${BEST[id]}`;
  box.append(input, document.createElement("output"), best);
  return box;
}

function refresh() {
  const on = features.filter(f => status.on.includes(f.id)), line = $("status");
  line.className = "status" + (status.error || !folder ? " warn" : on.length ? " on" : "");
  line.textContent = folder && !checked ? "Checking your game files" : status.error ? "This game can't be changed right now" : !folder ? "Path of Exile 2 wasn't found"
    : on.length === features.length && on.length ? "All options are on in your game"
    : on.length ? `${on.length} of ${features.length} options on in your game`
    : Object.keys(status.problems).length ? "Nothing from this app is on" : "Everything is off in your game";
  $("folder").textContent = folder ? "\u200e" + folder : "";        // the mark keeps the drive letter on the left
  $("browse").textContent = folder ? "Change" : "Choose folder";
  $("browse").disabled = busy;

  for (const f of features) {
    const b = tile(f.id), problem = status.problems[f.id], lit = chosen.has(f.id) && !problem;
    b.classList.toggle("blocked", !!problem); b.classList.remove("done");
    b.setAttribute("aria-checked", lit);
    b.disabled = busy || !!problem;
    b.querySelector(".about span").textContent = problem || f.description;
    document.querySelector(`[data-glow="${f.id}"]`).classList.toggle("on", lit);
    if (!f.setting) continue;
    const box = document.querySelector(`[data-tune="${f.id}"]`), input = box.querySelector("input"), text = SHOW[f.id](values[f.id]);
    input.disabled = busy || !lit;
    input.value = values[f.id];
    input.setAttribute("aria-valuetext", text);
    box.querySelector("output").textContent = text;
  }
  const usable = folder && !status.error && !busy;
  $("apply").disabled = !usable || !changes();
  $("restore").disabled = !usable || !on.length;
  $("play").disabled = !usable;
  if (!busy) $("play").querySelector(".label").textContent = changes() ? "Apply and play" : "Play";
  const show = !busy && !!notice;
  $("message").parentElement.classList.toggle("open", show);
  if (show) { $("message").textContent = notice[0]; $("message").className = "message " + notice[1]; }
}

async function work(task) {
  busy = true; refresh();
  let answer;
  try { answer = await task(); } catch (e) { answer = { error: "Something unexpected went wrong: " + (e.message || e) }; }
  busy = false; checked = true;
  if (answer.status) status = { on: [], values: {}, problems: {}, ...answer.status };
  if ("folder" in answer) folder = answer.folder;
  return answer;
}

window.onStep = (number, total, text) => {                          // called from Python
  const button = document.querySelector(".working");
  button.querySelector(".label").textContent = text;
  button.querySelector(".fill").style.transform = `scaleX(${number / total})`;
};

async function change(task, done, button = $("apply")) {
  button.classList.add("working");
  const answer = await work(task);
  button.classList.remove("working");
  $("apply").querySelector(".label").textContent = "Apply"; button.querySelector(".fill").style.transform = "";
  notice = answer.error ? [answer.error, "bad"] : [done, "good"];
  if (!answer.error) chosen = new Set(status.on.length ? status.on : []);
  refresh();
  if (!answer.error) for (const id of status.on) tile(id).classList.add("done");
}

async function look(task) {
  const answer = await work(task), problem = answer.error || status.error;
  notice = problem ? [problem, "bad"] : !folder ? ["Choose the folder where the game is installed.", ""]
    : answer.updated ? ["A game update switched your options off. Apply them again.", ""] : null;
  refresh();
}

$("apply").onclick = () => change(() => api.apply(choices()), wanted().length ? "Done. Start the game to see it." : "Your game files are the originals again.");
$("play").onclick = () => change(() => api.apply(choices(), true), "The game is starting.", $("play"));
$("restore").onclick = () => change(() => api.restore(), "Your game files are the originals again.");
$("browse").onclick = () => look(() => api.browse());
window.onfocus = () => { if (!busy && status.error) look(() => api.check()); };     // for example after an update has finished

async function start() {
  const first = await api.start();
  features = first.features; folder = first.folder; chosen = new Set(first.chosen); values = first.values;
  build();
  await look(() => api.check());
}

// Opened in a normal browser with ?demo, the page works with pretend answers. Handy for changing the design.
const query = new URLSearchParams(location.search);
const demo = {
  on: {}, wait: ms => new Promise(r => setTimeout(r, ms)),
  async start() {
    return { folder: "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Path of Exile 2", chosen: (query.get("chosen") ?? "map,atlas,delirium,zoom,elite,life,content,far").split(","), values: { map: .18, zoom: 2.4, elite: 20 }, features: [
      { id: "map", title: "Map reveal", description: "Shows the whole zone on your minimap from the start.", setting: { label: "Brightness", low: 0.05, high: 1, step: 0.01 } },
      { id: "atlas", title: "Map device reveal", description: "Clears the fog over the Atlas. Places the server hasn't sent you stay empty." },
      { id: "delirium", title: "Delirium reveal", description: "Removes the grey fog and the falling ash during Delirium." },
      { id: "zoom", title: "Zoom out", description: "Moves the camera further away from your character.", setting: { label: "Distance", low: 1.1, high: 3, step: 0.1 } },
      { id: "elite", title: "Elite monsters", description: "Shows nearby rare (yellow) and unique (red) monsters on the minimap.", setting: { label: "Refresh rate", low: 5, high: 30, step: 5 } },
      { id: "life", title: "Life bars", description: "Keeps a life bar over every monster and minion, not just hurt ones. Turn life bars on in the game's options." },
      { id: "content", title: "Content icons", description: "Shows strongboxes, shrines, essences and supplies on the minimap before you reach them." },
      { id: "far", title: "Far icons", description: "Shows boss rooms, exits, waypoints, checkpoints and supplies on the minimap from the start." }] };
  },
  async check() { return { status: { on: Object.keys(this.on), values: this.on, problems: query.has("blocked") ? { map: "Another tool already changed this. Switch it off there first." } : {} } }; },
  async apply(choices) { for (const [i, s] of ["Reading the index", "Changing the files", "Checking the result", "Saving a backup", "Writing to the game"].entries()) { onStep(i + 1, 5, s); await this.wait(450); } this.on = choices; return this.check(); },
  async restore() { onStep(1, 1, "Restoring the files"); await this.wait(600); this.on = {}; return this.check(); },
  async browse() { return {}; },
};
if (query.has("demo")) { api = demo; start(); }
else window.addEventListener("pywebviewready", () => { api = window.pywebview.api; start(); });
