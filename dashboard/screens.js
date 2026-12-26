// The Screens page: add a tablet, phone or touch monitor, see which are connected, remove them.
import { qr } from "./qr.js";

const $ = id => document.getElementById(id);
const el = (tag, text, more) => Object.assign(document.createElement(tag), { textContent: text }, more);
let known = { screens: [], addresses: [], port: 0 }, open = null;

const link = (s, address = known.addresses[0]) => s.kind === "monitor" ? `${location.origin}/screen/#${s.id}.${s.key}` : `http://${address}:${known.port}/#${s.id}.${s.key}`;

const STEPS = {
  tablet: () => ["Connect the tablet to the same Wi-Fi as this PC.", "Point its camera at the code and open the link.",
    "iPad: tap Share, then Add to Home Screen, and start it from the new icon. It then fills the screen. Android: use Full screen in the settings (gear).",
    "Tap the screen once. That turns on the sound and keeps the screen awake. If it still goes dark, set Auto-Lock to Never while you play."],
  phone: () => ["Connect the phone to the same Wi-Fi as this PC.", "Point its camera at the code and open the link.", "Hold it sideways.",
    "iPhone: tap Share, then Add to Home Screen, and start it from the new icon. It then fills the screen. Android: use Full screen in the settings (gear).",
    "Tap the screen once. That turns on the sound and keeps the screen awake."],
  monitor: s => [["Open it in its own window: ", el("a", "Open", { className: "button", href: link(s), target: "_blank", onclick: popup })], "Drag the window to the touch monitor.",
    "Tap the gear, then Full screen.", "Run Star Citizen in Borderless mode, so that it stays visible when you touch the other monitor."],
  other: s => ["Connect the computer to the same network as this PC.", ["Open this link there in Chrome or Edge: ", el("a", link(s), { href: link(s) })], "Tap the gear, then Full screen."],
};
function popup(e) {
  e.preventDefault();
  window.open(e.target.href, "sc-cockpit-" + open, "popup,width=1024,height=600");
}

function picture(text) {
  const m = qr(text), n = m.length + 8;
  const d = m.flatMap((row, y) => row.map((c, x) => c ? `M${x + 4} ${y + 4}h1v1h-1z` : "")).join("");
  return `<svg viewBox="0 0 ${n} ${n}" shape-rendering="crispEdges" role="img" aria-label="QR code with the link"><path fill="#fff" d="M0 0h${n}v${n}H0z"/><path d="${d}"/></svg>`;
}

function show(id) {
  const s = known.screens.find(s => s.id === id);
  open = s ? id : null;
  $("steps").hidden = !s;
  for (const b of $("kinds").children) b.classList.toggle("on", !!s && b.dataset.kind === s.kind);
  if (!s) return;
  $("title").textContent = s.name;
  $("code").innerHTML = s.kind === "tablet" || s.kind === "phone" ? picture(link(s)) : "";
  $("todo").replaceChildren(...STEPS[s.kind](s).map(t => { const li = document.createElement("li"); li.append(...[t].flat()); return li; }));
  $("help").hidden = s.kind === "monitor";
  const rest = known.addresses.slice(1);
  $("others").hidden = !rest.length;
  $("others").replaceChildren("This PC has more than one network. Other links to try: ", ...rest.flatMap(a => [el("a", link(s, a), { href: link(s, a) }), " "]));
  state();
}
function state() {
  const s = known.screens.find(s => s.id === open);
  if (!s) return;
  $("state").textContent = known.problem && s.kind !== "monitor" ? known.problem : s.on ? "Connected" : "Waiting for the screen";
  $("state").classList.toggle("on", s.on);
}

async function refresh() {
  let now;
  try { now = await (await fetch("/api/screens")).json(); } catch { $("state").textContent = "The bridge is not running"; $("state").classList.remove("on"); return; }
  const same = JSON.stringify(now) === JSON.stringify(known), moved = String(now.addresses) !== String(known.addresses);
  known = now;
  if (same) return;
  $("yours").hidden = !known.screens.length;
  $("list").replaceChildren(...known.screens.map(s => {
    const li = document.createElement("li");
    li.append(el("span", s.name, { className: "name" }), el("small", s.on ? "Connected" : "Not connected", { className: s.on ? "on" : "" }),
      el("button", s.kind === "monitor" || s.kind === "other" ? "Show steps" : "Show code", { onclick: () => { show(s.id); $("steps").scrollIntoView({ behavior: "smooth" }); } }), el("button", "Remove", { onclick: () => remove(s) }));
    return li;
  }));
  if (moved && open) show(open); else state();
}
async function remove(s) {
  if (!confirm(`Remove ${s.name}? Its link stops working.`)) return;
  await fetch("/api/screens/" + s.id, { method: "DELETE" });
  await refresh();
  if (open === s.id) show(null);
}
$("kinds").onclick = async e => {
  const b = e.target.closest("button");
  if (!b) return;
  const unused = known.screens.find(s => s.id === open && s.kind === b.dataset.kind && !s.on);  // pressed twice
  if (unused) return;
  const label = b.querySelector("b").textContent, n = known.screens.filter(s => s.kind === b.dataset.kind).length;
  const s = await (await fetch("/api/screens", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: b.dataset.kind, name: n ? `${label} ${n + 1}` : label }) })).json();
  await refresh();
  show(s.id);
  $("steps").scrollIntoView({ behavior: "smooth" });
};
await refresh();
setInterval(refresh, 2000);
