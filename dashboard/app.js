// SC Cockpit test dashboard: renders bridge state, sends button presses.
"use strict";

const $ = (id) => document.getElementById(id);
const ANN_KEYS = ["pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl"];
const POWER_KEYS = [
  ["powerplants", "Power plant"], ["engines", "Engines"], ["weapons", "Weapons"],
  ["shield_generators", "Shield gen"], ["shield_emitters", "Emitters"], ["coolers", "Coolers"],
  ["life_support", "Life support"], ["gravity_generators", "Gravity"], ["sensors", "Sensors"],
];
const IFCS_KEYS = [
  ["ifcs_coupled", "COUPLED"], ["ifcs_esp", "ESP"], ["ifcs_g_safe", "G-SAFE"],
  ["ifcs_cruise_mode", "CRUISE"], ["ifcs_speed_limiter", "LIMITER"],
  ["ifcs_proximity_assist", "PROX ASSIST"], ["ifcs_gravity_compensation", "GRAV COMP"],
  ["ifcs_stability", "STABILITY"],
];

let ws = null;
let actions = [];
let canPress = true;
let tab = localStorage.getItem("sc-tab") || "";
let nextId = 1;

// ---------- helpers ----------
const num = (v, d = 0) => (v === undefined || v === null || v === "" ? "—" : Number(v).toFixed(d));
const pct = (cur, max) => (max ? Math.max(0, Math.min(1, cur / max)) : 0);
const enumTail = (v, prefix) => (v || "").replace(prefix, "").replace(/_/g, " ").toLowerCase();

function setBar(id, frac, label, invert = false) {
  const b = $("bar-" + id);
  if (!b) return;
  const f = Math.max(0, Math.min(1, Number(frac) || 0));
  b.style.width = (f * 100).toFixed(1) + "%";
  const level = invert ? 1 - f : f;
  b.className = level < 0.15 ? "crit" : level < 0.3 ? "low" : "";
  const v = $("v-" + id);
  if (v) v.textContent = label !== undefined ? label : Math.round(f * 100) + "%";
}

function pill(id, cls, text) {
  const el = $(id);
  el.className = "pill " + (cls || "");
  if (text) el.textContent = text;
}

function deployPill(id, name, state) {
  const s = enumTail(state, "VEHICLE_COMPONENT_DEPLOYMENT_STATE_");
  if (!state) return pill(id, "", name + " —");
  const cls = s === "deployed" ? "on" : s === "deploying" || s === "retracting" ? "warn" : "";
  pill(id, cls, name + " " + (s === "deployed" ? "down" : s === "retracted" ? "up" : s));
}

function humanAction(name) {
  return name.replace(/^v_/, "").replace(/_/g, " ").replace(/\b\w/, (c) => c.toUpperCase());
}

// Game categories -> tab labels, in the order a pilot wants them.
const CAT_ORDER = ["spaceship_movement", "spaceship_power", "spaceship_weapons", "spaceship_general",
  "spaceship_quantum", "seat_general", "lights_controller", "spaceship_scanning", "spaceship_radar",
  "spaceship_mining", "spaceship_salvage", "spaceship_docking", "spaceship_target_hailing", "player",
  "player_choice", "player_input_optical_tracking", "player_emotes"];
const CAT_LABEL = { spaceship_movement: "Flight", spaceship_power: "Power", spaceship_general: "Ship",
  spaceship_quantum: "Quantum", seat_general: "Seat", lights_controller: "Lights", spaceship_radar: "Radar",
  spaceship_docking: "Docking", spaceship_target_hailing: "Hail", player: "Player", player_emotes: "Emotes",
  spaceship_weapons: "Weapons", spaceship_scanning: "Scan", spaceship_mining: "Mining",
  spaceship_salvage: "Salvage", player_choice: "Inventory", player_input_optical_tracking: "VR" };
const catLabel = (c) => CAT_LABEL[c] || c.replace(/^spaceship_/, "").replace(/_/g, " ");
const catRank = (c) => { const i = CAT_ORDER.indexOf(c); return i < 0 ? 99 : i; };

// A stray touch must never eject you or blow up the ship: these need a second tap.
const DANGER = /eject|self_destruct|emergency_exit|jettison|^v_power_(toggle|set_off|toggle_thrusters|set_thrusters_off)$/;

// ---------- static scaffolding ----------
$("ann").innerHTML = ANN_KEYS.map((k) => `<div class="ann" id="ann-${k}">${k.toUpperCase()}</div>`).join("");
$("power").innerHTML = POWER_KEYS.map(([k, l]) => `<div class="pwr" id="pwr-${k}">${l}</div>`).join("");
$("ifcs").innerHTML = IFCS_KEYS.map(([k, l]) => `<span id="ifcs-${k}">${l}</span>`).join("");

// Scale the 1024x600 frame down if the window is smaller.
function fit() {
  const s = Math.min(1, (innerWidth - 16) / 1024, (innerHeight - 40) / 600);
  $("frame").style.transform = s < 1 ? `scale(${s})` : "";
}
addEventListener("resize", fit);
// Mouse wheel scrolls the tab strip sideways (touch can just swipe).
$("tabs").addEventListener("wheel", (e) => { $("tabs").scrollLeft += e.deltaY; e.preventDefault(); }, { passive: false });
fit();

// ---------- render ----------
function render(msg) {
  const link = msg.link || {};
  $("link-dot").className = "dot " + (link.status || "");
  $("link-text").textContent = (msg.mock ? "mock · " : "") + (link.status || "?");
  $("link-text").title = link.detail || "";

  const st = msg.state || {};
  // Frames are full snapshots: a missing section means it does not apply now.
  for (const col of document.querySelectorAll(".col[data-section]")) {
    col.classList.toggle("stale", !st[col.dataset.section]);
  }

  const veh = (st.vehicle && st.vehicle.state) || {};
  const flight = veh.flight || {};
  const ins = flight.instruments || {};
  const set = flight.settings || {};
  const fstate = flight.state || {};
  const actor = st.actor || {};
  const astate = actor.state || {};
  const vit = actor.vitals || {};
  const game = st.game || {};
  const dbg = game.debug || {};

  // top bar
  $("ship-name").textContent = veh.name || (astate.locomotion ? enumTail(astate.locomotion, "ACTOR_LOCOMOTION_STATE_") : "No ship");
  $("ship-maker").textContent = veh.manufacturer || "";
  const mm = enumTail((veh.master_mode || {}).mode, "VEHICLE_MASTER_MODE_");
  $("master-mode").textContent = mm ? mm.toUpperCase() : "—";
  $("master-mode").className = "chip " + (mm === "scm" ? "scm" : mm === "navigation" ? "nav" : "");
  const loc = astate.location || {};
  const hier = (loc.hierarchy || []).map((l) => l.display_name).filter(Boolean);
  $("location").innerHTML = hier.length
    ? hier.slice(0, -1).join(" › ") + (hier.length > 1 ? " › " : "") + `<b>${hier[hier.length - 1]}</b>` +
      (loc.armistice_zone ? " · <span style='color:var(--green)'>armistice</span>" : "")
    : "—";
  $("uec").textContent = astate.uec_balance !== undefined ? Number(astate.uec_balance).toLocaleString() : "—";
  // FPS/ping only come with the game's debug info, which LIVE does not send by default.
  document.querySelector(".perf").style.display = dbg.fps ? "" : "none";
  $("fps").textContent = num(dbg.fps);
  $("ping").textContent = num((dbg.network || {}).ping_ms);

  // annunciators
  const ann = veh.annunciators || {};
  for (const k of ANN_KEYS) {
    const s = enumTail(ann[k], "ANNUNCIATOR_STATE_");
    const el = $("ann-" + k);
    let cls = "ann";
    if (s === "nominal") cls += " nominal";
    else if (s.startsWith("minor")) cls += " minor";
    else if (s.startsWith("major")) cls += " major";
    if (s.endsWith("flashing")) cls += " flash";
    el.className = cls;
  }
  // power
  const pwr = veh.power || {};
  for (const [k] of POWER_KEYS) $("pwr-" + k).className = "pwr" + (pwr[k] ? " on" : "");
  pill("st-lights", veh.lights_enabled ? "on" : "", "Lights " + (veh.lights_enabled ? "on" : "off"));
  const doors = veh.doors || {};
  const dOpen = enumTail(doors.open_state, "DOOR_OPEN_STATE_");
  const dLock = enumTail(doors.lock_state, "DOOR_LOCK_STATE_");
  pill("st-doors", dOpen === "opened" ? "warn" : dOpen ? "on" : "", "Doors " + (dOpen || "—"));
  pill("st-lock", dLock === "locked" ? "on" : "", dLock ? (dLock === "locked" ? "Locked" : "Unlocked") : "Lock —");

  // flight
  const jumping = enumTail((veh.quantum_travel || {}).state, "QUANTUM_TRAVEL_STATE_") === "traveling";
  $("speed").textContent = jumping ? "quantum" : num(ins.speed);  // the game's number stands still in a jump
  $("alt").textContent = ins.altitude !== undefined ? num(ins.altitude) + " m" : "—";
  $("ralt").textContent = ins.radar_altitude > 1e30 ? "in space" : num(ins.radar_altitude) + " m";
  $("vsi").textContent = num(ins.vertical_speed_indicator, 1);
  $("hdg").textContent = num(ins.heading) + "°";
  const g = ins.g_meter || {};
  $("gmeter").textContent = g.max ? `${num(g.current, 1)}/${num(g.max, 0)}` : "—";
  setBar("h2", ins.hydrogen_fuel);
  setBar("qt", ins.quantum_fuel);
  setBar("boost", (ins.boost || {}).reserves);
  setBar("hull", veh.health);
  deployPill("st-gear", "Gear", fstate.gear);
  deployPill("st-vtol", "VTOL", fstate.vtol);
  pill("st-landed", fstate.is_landed ? "on" : "", fstate.is_landed ? "Landed" : "Flying");
  for (const [k] of IFCS_KEYS) {
    const a = set[k] || {};
    const el = $("ifcs-" + k);
    el.className = a.enabled && a.active ? "on" : "";
    el.style.display = a.enabled === false && !a.active ? "none" : "";
  }

  // quantum
  const qt = veh.quantum_travel || {};
  const qs = enumTail(qt.state, "QUANTUM_TRAVEL_STATE_");
  $("qt-state").textContent = qs || "—";
  $("qt-state").className = qs === "traveling" ? "traveling" : "";
  $("qt-dest").textContent = qt.destination ? "→ " + qt.destination.display_name : "";
  setBar("spool", qt.spool_ratio);
  setBar("cal", qt.calibration_ratio);
  $("qt-eta").textContent = qt.eta_seconds !== undefined
    ? `ETA ${Math.round(qt.eta_seconds)} s · ${(Number(qt.remaining_distance_m || 0) / 1e9).toFixed(2)} Gm`
    : "";

  // shields
  const faces = (veh.shields || {}).faces || [];
  const fEl = $("shield-faces");
  if (fEl.children.length !== faces.length) {
    fEl.innerHTML = faces.map(() => '<div class="face"><b></b></div>').join("") || '<span class="muted">—</span>';
  }
  faces.forEach((f, i) => { fEl.children[i].firstChild.style.width = (f * 100).toFixed(0) + "%"; });

  // pilot
  $("pilot-name").textContent = astate.player_name || "";
  // Oxygen comes as 0..1, the rest as 0..100: label small scales as a percentage.
  const gauge = (key, id) => {
    const v = vit[key] || {};
    setBar(id, pct(v.current, v.max), !v.max ? "—" : v.max <= 1 ? Math.round(pct(v.current, v.max) * 100) + "%" : num(v.current));
  };
  gauge("health", "hp"); gauge("oxygen", "o2"); gauge("hunger", "food"); gauge("thirst", "drink");
  $("hr").textContent = num(vit.heart_rate);
  $("temp").textContent = num((vit.body_temperature || {}).current, 1);
  $("ext").textContent = num((actor.environment || {}).external_temperature);

  const con = (astate.tracked_contract || {}).details;
  $("contract").innerHTML = con && con.title
    ? `<b>${esc(con.title)}</b>${esc((con.current_objective || {}).text || "")}<br><small>${esc(con.giver_name || "")} · ${con.objectives_completed}/${con.objectives_total} objectives</small>`
    : '<span class="muted">No tracked contract</span>';

  const cms = ((st.weapons || {}).countermeasures || []);
  const guns = ((st.weapons || {}).weapons || []);
  const ready = guns.filter((w) => w.ready_to_fire).length;
  $("cm").innerHTML = (guns.length ? `guns <b>${ready}/${guns.length}</b> · ` : "") +
    cms.map((c) => `${enumTail(c.type, "COUNTERMEASURE_TYPE_")} <b>${c.amount}</b>`).join(" · ") +
    (st.weapons && st.weapons.preset_name ? ` · preset <b>${esc(st.weapons.preset_name)}</b>` : "");

  $("events").innerHTML = (msg.events || []).slice(0, 6).map((e) =>
    `<li>${new Date(e.t).toLocaleTimeString()} <b>${e.type.replace(/_/g, " ").toLowerCase()}</b></li>`).join("");
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ---------- buttons ----------
function renderTabs() {
  const cats = [...new Set(actions.map((a) => a.category || "Other"))].sort((a, b) => catRank(a) - catRank(b));
  if (!cats.includes(tab)) tab = cats[0] || "";
  $("tabs").innerHTML = cats.map((c) => `<button class="${c === tab ? "active" : ""}" data-cat="${esc(c)}">${esc(catLabel(c))}</button>`).join("");
  for (const b of $("tabs").children) b.onclick = () => { tab = b.dataset.cat; localStorage.setItem("sc-tab", tab); renderTabs(); };
  const active = $("tabs").querySelector(".active");
  if (active) active.scrollIntoView({ block: "nearest", inline: "nearest" });
  renderButtons();
}

let actionsError = "";
function renderButtons() {
  const grid = $("btn-grid");
  const list = actions.filter((a) => (a.category || "Other") === tab);
  if (!list.length) {
    grid.innerHTML = `<div class="empty">${actionsError ? esc(actionsError) + " — turn on Trigger Actions in the game's Options." : "No actions yet. They appear once the game is connected."}</div>`;
    return;
  }
  grid.innerHTML = list.map((a) =>
    `<button class="act${DANGER.test(a.action_name) ? " danger" : ""}" data-name="${esc(a.action_name)}" data-hold="${a.holdable ? 1 : 0}" ${canPress ? "" : "disabled"}>` +
    `${esc(humanAction(a.action_name))}${a.holdable ? '<span class="hold">HOLD</span>' : ""}</button>`).join("");
  for (const b of grid.children) wireButton(b);
}

function wireButton(b) {
  let down = 0;
  b.addEventListener("pointerdown", (e) => { down = performance.now(); b.classList.add("pressed"); b.setPointerCapture(e.pointerId); });
  b.addEventListener("pointerup", () => {
    b.classList.remove("pressed");
    if (!down) return;
    const held = performance.now() - down;
    down = 0;
    if (b.classList.contains("danger") && !b.classList.contains("armed")) {
      b.classList.add("armed");
      b.dataset.label = b.dataset.label || b.innerHTML;
      b.innerHTML = "Tap again to confirm";
      clearTimeout(b._disarm);
      b._disarm = setTimeout(() => { b.classList.remove("armed"); b.innerHTML = b.dataset.label; }, 3000);
      return;
    }
    if (b.classList.contains("armed")) {
      clearTimeout(b._disarm);
      b.classList.remove("armed");
      b.innerHTML = b.dataset.label;
    }
    const holdMs = b.dataset.hold === "1" && held > 300 ? Math.min(5000, Math.round(held)) : undefined;
    send({ type: "trigger", id: nextId++, action: b.dataset.name, hold_ms: holdMs });
  });
  b.addEventListener("pointercancel", () => { down = 0; b.classList.remove("pressed"); });
}

function showResult(r) {
  const ok = r.status === "OK";
  const t = $("toast");
  t.className = ok ? "ok" : "bad";
  t.textContent = `${r.action}: ${r.status}${r.message && !ok ? " — " + r.message : ""}`;
  const b = document.querySelector(`.act[data-name="${CSS.escape(r.action || "")}"]`);
  if (b) { b.classList.add(ok ? "ok" : "bad"); setTimeout(() => b.classList.remove("ok", "bad"), 600); }
}

// ---------- socket ----------
function send(obj) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj)); }

function connect() {
  ws = new WebSocket(`ws://${location.host}/ws${location.search}`);
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") render(msg);
    else if (msg.type === "actions") {
      actions = msg.actions || [];
      actionsError = msg.error || "";
      if (msg.can_press !== undefined) canPress = msg.can_press;
      renderTabs();
    } else if (msg.type === "trigger_result") showResult(msg);
  };
  ws.onclose = () => {
    $("link-dot").className = "dot";
    $("link-text").textContent = "bridge offline";
    setTimeout(connect, 1500);
  };
}
connect();
