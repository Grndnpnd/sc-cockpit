// Runs the panel's own pages (panel.wasm) on any screen: draws them, takes touches, plays the sounds, and talks to the bridge.
import { hmac } from "./hmac.js";

const W = 1024, H = 600, FONTS = ["500 14px ox", "500 16px ox", "500 20px ox", "600 30px ox", "600 84px ox", "20px icons", "34px icons"];
const canvas = document.getElementById("screen"), shade = document.getElementById("shade"), note = document.getElementById("note");
const ctx = canvas.getContext("2d", { alpha: false });
const host = globalThis.cockpitApp;  // the iPad app around this page: it has its own connection, sound and voice commands
const [id, key] = host ? host.screen : location.hash.slice(1).split(".");  // from the QR code. What follows # is never sent to a server
const store = "sc-cockpit" + (id || "");
const tablet = /Mobi|Android|iPad|iPhone/.test(navigator.userAgent) || (/Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);  // an iPad says it is a Mac
const alone = !!host || !window.toolbar.visible || matchMedia("(display-mode: standalone)").matches || !!navigator.standalone;
// A window of its own on the gaming PC. The bridge finds it by this name and takes the touches for it: see bridge/focus.py.
const own = alone && !tablet && !host ? "SC Cockpit panel " + hex(crypto.getRandomValues(new Uint8Array(3))) : "";
if (own) document.title = own;
let wasm, socket, away = 2, awaySince = performance.now();

function say(text) { note.hidden = !text; note.textContent = text || ""; }

function hex(b) { return Array.from(b, x => x.toString(16).padStart(2, "0")).join(""); }

// ---------- memory shared with the program ----------
const bytes = () => new Uint8Array(wasm.memory.buffer);
const read = (at, n) => new TextDecoder().decode(bytes().slice(at, at + n));
function give(text, use) {
  const data = new TextEncoder().encode(text + "\0"), at = wasm.room(data.length);
  bytes().set(data, at);
  use(at);
  wasm.done(at);
}
const now = () => Math.floor(performance.now()) + 1;

// ---------- drawing ----------
let scale = 1, left = 0, top = 0, clip = "";
function measure() {
  const dots = Math.min(window.devicePixelRatio || 1, 3), w = innerWidth, h = innerHeight;
  canvas.width = Math.round(w * dots);
  canvas.height = Math.round(h * dots);
  const css = getComputedStyle(document.getElementById("safe")), safe = side => parseFloat(css["padding" + side]) || 0;  // the notch
  const room = [w - safe("Left") - safe("Right"), h - safe("Top") - safe("Bottom")];
  scale = Math.min(room[0] / W, room[1] / H) * dots;
  left = Math.round(safe("Left") * dots + (room[0] * dots - W * scale) / 2);
  top = Math.round(safe("Top") * dots + (room[1] * dots - H * scale) / 2);
}

const colours = new Map();
function colour(c) {
  c >>>= 0;
  let s = colours.get(c);
  if (!s) colours.set(c, s = "#" + c.toString(16).padStart(8, "0"));
  return s;
}
const letters = new Map();
const pictures = new Map();
function tinted(at, w, h, version, rgb) {  // a ship picture is only light and dark: this gives it its colour
  const name = `${at} ${version} ${rgb}`;
  let c = pictures.get(name);
  if (!c) {
    for (const k of pictures.keys()) if (+k.split(" ")[1] !== version) pictures.delete(k);
    if (pictures.size > 12) pictures.clear();
    c = document.createElement("canvas");
    c.width = w; c.height = h;
    const p = c.getContext("2d"), d = p.createImageData(w, h), from = bytes().subarray(at, at + w * h);
    for (let i = 0; i < w * h; i++) {
      d.data[4 * i] = rgb >> 16; d.data[4 * i + 1] = rgb >> 8 & 255; d.data[4 * i + 2] = rgb & 255; d.data[4 * i + 3] = from[i];
    }
    p.putImageData(d, 0, 0);
    pictures.set(name, c);
  }
  return c;
}

const page = {
  begin() {
    ctx.restore();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#05080b";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.setTransform(scale, 0, 0, scale, left, top);
    ctx.save();
    clip = "";
  },
  clip(x, y, w, h) {
    const is = `${x} ${y} ${w} ${h}`;
    if (is === clip) return;
    clip = is;
    ctx.restore(); ctx.save();
    ctx.beginPath(); ctx.rect(x, y, w, h); ctx.clip();
  },
  fill(x, y, w, h, r, c) {
    ctx.fillStyle = colour(c);
    if (w >= W && h >= H && (c & 255) === 255) {  // a page's background goes on to the edges of the screen
      ctx.restore();
      ctx.save();
      clip = "";
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.fillStyle = colour(c);
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.setTransform(scale, 0, 0, scale, left, top);
      return;
    }
    if (!r) { ctx.fillRect(x, y, w, h); return; }
    ctx.beginPath(); ctx.roundRect(x, y, w, h, Math.min(r, w / 2, h / 2)); ctx.fill();
  },
  edge(x, y, w, h, r, width, sides, c) {
    if ((sides & 15) === 15) {
      ctx.strokeStyle = colour(c); ctx.lineWidth = width;
      ctx.beginPath(); ctx.roundRect(x + width / 2, y + width / 2, w - width, h - width, Math.max(0, Math.min(r, w / 2, h / 2) - width / 2)); ctx.stroke();
      return;
    }
    ctx.fillStyle = colour(c);
    if (sides & 1) ctx.fillRect(x, y + h - width, w, width);
    if (sides & 2) ctx.fillRect(x, y, w, width);
    if (sides & 4) ctx.fillRect(x, y, width, h);
    if (sides & 8) ctx.fillRect(x + w - width, y, width, h);
  },
  arc(x, y, r, width, from, to, rounded, c) {
    ctx.strokeStyle = colour(c); ctx.lineWidth = width; ctx.lineCap = rounded ? "round" : "butt";
    ctx.beginPath(); ctx.arc(x + .5, y + .5, r - width / 2, from * Math.PI / 180, to * Math.PI / 180); ctx.stroke();
  },
  line(x1, y1, x2, y2, width, c) {
    ctx.strokeStyle = colour(c); ctx.lineWidth = width; ctx.lineCap = "butt";
    const flat = y1 === y2, up = x1 === x2;  // both ends are part of it
    ctx.beginPath();
    ctx.moveTo(x1 + (flat ? 0 : .5), y1 + (up ? 0 : .5));
    ctx.lineTo(x2 + (flat ? 1 : .5), y2 + (up ? 1 : .5));
    ctx.stroke();
  },
  letter(font, code, x, y, c) {
    let s = letters.get(code);
    if (!s) letters.set(code, s = String.fromCodePoint(code));
    if (page.font !== font || page.fontClip !== clip) { ctx.font = FONTS[font]; page.font = font; page.fontClip = clip; }
    ctx.fillStyle = colour(c);
    ctx.fillText(s, x, y);
  },
  triangle(x1, y1, x2, y2, x3, y3, c) {
    ctx.fillStyle = colour(c);
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.lineTo(x3, y3); ctx.closePath(); ctx.fill();
  },
  image(at, w, h, version, x, y, c) {
    c >>>= 0;
    if (!(c & 255)) return;
    ctx.globalAlpha = (c & 255) / 255;
    ctx.drawImage(tinted(at, w, h, version, c >>> 8), x, y);
    ctx.globalAlpha = 1;
  },
  sound(at, n) { play(read(at, n)); },
  app(at, n) { host?.pressed(read(at, n)); },
  save(at, n) { try { localStorage.setItem(store, read(at, n)); } catch {} },
  send(at, n) { if (socket?.readyState === 1 && socket.ready) socket.send(read(at, n)); },
  look(bright) { shade.style.opacity = (1 - Math.pow(bright / 100, .6)).toFixed(3); },
  settings(open) { settings = !!open; sheet(); },
  full() {
    const root = document.documentElement, on = document.fullscreenElement || document.webkitFullscreenElement;
    if (on) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    else (root.requestFullscreen || root.webkitRequestFullscreen)?.call(root);
  },
};

// ---------- sound (the same packed file as on the panel: IMA ADPCM, 24 kHz) ----------
const STEPS = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143,
  157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878,
  2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289,
  16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767], MOVES = [-1, -1, -1, -1, 2, 4, 6, 8];
let audio, pack, effect, speaking, queue = [];
const sounds = new Map();

function unpack(name) {
  if (sounds.has(name)) return sounds.get(name);
  const v = new DataView(pack), count = v.getUint32(0, true);
  for (let k = 0; k < count; k++) {
    const e = 4 + 28 * k, label = String.fromCharCode(...new Uint8Array(pack, e, 16)).split("\0")[0];
    if (label !== name) continue;
    const from = new Uint8Array(pack, v.getUint32(e + 20, true)), n = v.getUint32(e + 24, true), out = new Float32Array(n);
    for (let i = 0, guess = 0, step = 0; i < n; i++) {
      const code = i & 1 ? from[i >> 1] >> 4 : from[i >> 1] & 15, size = STEPS[step];
      const diff = (size >> 3) + (code & 4 ? size : 0) + (code & 2 ? size >> 1 : 0) + (code & 1 ? size >> 2 : 0);
      guess = Math.max(-32768, Math.min(32767, code & 8 ? guess - diff : guess + diff));
      step = Math.max(0, Math.min(88, step + MOVES[code & 7]));
      out[i] = guess / 32768;
    }
    const s = { out, spoken: v.getUint32(e + 16, true) };
    if (!host) (s.buffer = audio.createBuffer(1, n, 24000)).copyToChannel(out, 0);
    sounds.set(name, s);
    return s;
  }
}
function start(s) {
  const n = audio.createBufferSource(), g = audio.createGain(), v = wasm.volume() / 100;
  g.gain.value = v * v;
  n.buffer = s.buffer;
  n.connect(g).connect(audio.destination);
  n.start();
  return n;
}
function speak() {  // one line after another
  if (speaking || !queue.length) return;
  speaking = start(queue.shift());
  speaking.onended = () => { speaking = null; speak(); };
}
function play(name) {
  if (!pack || document.hidden || (!host && audio?.state !== "running")) return;
  const s = unpack(name);
  if (!s || !wasm.volume() || !wasm.allowed(s.spoken)) return;
  if (host) { host.play(name, s); return; }
  if (s.spoken) { if (queue.length < 4) queue.push(s); speak(); return; }
  effect?.stop();
  effect = start(s);
}

// ---------- staying awake ----------
// The proper way (wakeLock) only works on a secure page. Elsewhere a tiny silent video that keeps playing does it.
let lock, film;
async function awake(on) {
  if (navigator.wakeLock) {
    if (on && !lock && !document.hidden) { try { lock = await navigator.wakeLock.request("screen"); lock.onrelease = () => { lock = null; }; return; } catch {} }
    if (lock) { if (!on) lock.release(); return; }
  }
  if (!film && on) {
    film = document.createElement("video");
    film.src = "awake.mp4";
    film.playsInline = true;
    film.setAttribute("playsinline", "");
    film.title = "SC Cockpit";
    film.ontimeupdate = () => { if (film.currentTime > 2) film.currentTime = Math.random(); };  // iPads let a looping video sleep
    document.body.append(film);
  }
  if (film) on ? film.play().catch(() => {}) : film.pause();
}
function firstTouch() {  // browsers only allow sound after a touch
  if (host) return;
  if (!audio) {
    if (navigator.audioSession) navigator.audioSession.type = "playback";  // anything else is mute while an iPad or iPhone is in silent mode
    audio = new (window.AudioContext || window.webkitAudioContext)();
  }
  if (audio.state !== "running") audio.resume();
  awake(true);
}

// ---------- touch ----------
let finger = null;
function touch(x, y, down) { wasm?.touch((x - left) / scale, (y - top) / scale, down, now()); }
function touched(e, down) {
  const dots = canvas.width / innerWidth;
  touch(e.clientX * dots, e.clientY * dots, down);
}
let touches = 0, settings = false;
function sheet() {  // sound and full screen need a real touch, so it waits for the first one and stays away from the settings
  if (own && socket?.ready) socket.send(JSON.stringify({ t: "sheet", on: touches > 0 && !settings }));
}
canvas.addEventListener("pointerdown", e => {
  if (finger !== null) return;
  finger = e.pointerId;
  canvas.setPointerCapture(finger);
  touched(e, 1);
});
canvas.addEventListener("pointermove", e => { if (e.pointerId === finger) touched(e, 1); });
for (const name of ["pointerup", "pointercancel"]) canvas.addEventListener(name, e => {
  if (e.pointerId !== finger) return;
  finger = null;
  touched(e, 0);
  firstTouch();
  if (!touches++) sheet();
});
document.addEventListener("touchend", firstTouch);  // on some iPads only this one counts as a touch for sound
for (const name of ["contextmenu", "touchstart", "gesturestart", "dblclick"]) document.addEventListener(name, e => e.preventDefault(), { passive: false });

// ---------- ship pictures ----------
let pieces = null;
async function ship(m) {
  if (m.t === "i0") { pieces = { size: m.n, idle: m.idle ? 1 : 0, list: [] }; return; }
  if (!pieces) return;
  if (m.t === "i") { pieces.list[m.k] = Uint8Array.from(atob(m.d), c => c.charCodeAt(0)); return; }
  const p = pieces;
  pieces = null;
  let ok = 0;
  try {
    const layers = new Uint8Array(await new Response(new Blob(p.list).stream().pipeThrough(new DecompressionStream("deflate"))).arrayBuffer());
    if (layers.length === wasm.shipBytes()) { bytes().set(layers, wasm.shipRoom()); ok = 1; }
  } catch {}
  give(JSON.stringify(m.b || []), at => wasm.ship(ok, p.idle, at));
  if (socket?.ready) socket.send(JSON.stringify({ t: "ship", ok: true, miss: [] }));  // over a socket nothing gets lost, so never ask again
}

// ---------- the bridge ----------
function connect() {
  const s = socket = host ? host.open() : new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/screen/ws`);
  const mine = hex(crypto.getRandomValues(new Uint8Array(16)));
  let heard = Date.now(), theirs = "";
  const watch = setInterval(() => { if (Date.now() - heard > 8000) s.close(); }, 2000);
  s.onmessage = e => {
    heard = Date.now();
    for (const text of e.data.split("\n")) {
      if (!text) continue;
      if (!s.ready) {
        const m = JSON.parse(text);
        if (m.t === "who") { theirs = m.n; s.send(JSON.stringify(key ? { t: "me", own, id, n: mine, proof: hmac(key, "screen" + m.n + mine) } : { t: "me", own })); }
        else if (m.t === "no") { s.refused = true; say(m.m); }
        else if (m.t === "yes" && (!key || m.proof === hmac(key, "bridge" + mine + theirs))) { s.ready = true; say(""); wasm.hello(); sheet(); }
        continue;
      }
      if (text.startsWith('{"t": "no"')) { s.refused = true; s.ready = false; say(JSON.parse(text).m); continue; }
      if (text.startsWith('{"t": "touch"')) { const m = JSON.parse(text); touch(m.x, m.y, m.d); continue; }
      if (/^\{"t":"i[01]?"/.test(text)) { ship(JSON.parse(text)); continue; }
      if (host && text.startsWith('{"t":"v')) host.phrases(JSON.parse(text));
      give(text, at => wasm.line(at, now()));
    }
  };
  s.onclose = () => { clearInterval(watch); setTimeout(connect, s.refused ? 5000 : 1000); };
}

function frame() {
  const was = away;
  away = wasm.frame(now());
  if (away !== was) awaySince = performance.now();
  requestAnimationFrame(frame);
}
setInterval(() => {  // let the tablet sleep when there has been nothing to show for a while
  const on = !document.hidden && (away === 0 || performance.now() - awaySince < 600000);
  if (host) host.awake(on, away);
  else if (audio) awake(on);
}, 5000);
addEventListener("resize", measure);
document.addEventListener("visibilitychange", () => { if (!document.hidden && audio) { audio.resume(); measure(); } });

try {
  const wasi = { fd_close: () => 0, fd_seek: () => 0, fd_write: (fd, list, n, wrote) => {
    const v = new DataView(wasm.memory.buffer);
    let all = 0;
    for (let i = 0; i < n; i++) all += v.getUint32(list + 8 * i + 4, true);
    v.setUint32(wrote, all, true);
    return 0;
  } };
  const [built] = await Promise.all([
    WebAssembly.instantiateStreaming(fetch("panel.wasm"), { page, wasi_snapshot_preview1: wasi }),
    ...FONTS.map(f => document.fonts.load(f, f.includes("icons") ? "\u{F0493}" : "A")),
  ]);
  wasm = built.instance.exports;
  wasm._initialize?.();
  measure();
  ctx.save();
  let kept = {};
  try { kept = JSON.parse(localStorage.getItem(store)) || {}; } catch {}
  wasm.settings(kept.effects ?? 1, kept.callouts ?? 1, kept.server ?? 0, kept.volume ?? 60, kept.bright ?? 100);
  const root = document.documentElement;
  wasm.canFill(host || (tablet && alone) || !(root.requestFullscreen || root.webkitRequestFullscreen) ? 0 : 1);
  if (host) wasm.app(kept.voice ?? 0);
  wasm.start(crypto.getRandomValues(new Uint32Array(1))[0]);
  fetch("sounds.bin").then(r => r.arrayBuffer()).then(b => { pack = b; });
  host?.started({ wasm, play, voice: kept.voice ?? 0, send: m => { if (socket?.ready && socket.readyState === 1) socket.send(JSON.stringify(m)); } });
  requestAnimationFrame(frame);
  connect();
} catch (e) {
  say("This browser is too old for SC Cockpit.\nIt needs iPadOS 16.4, or Chrome or Edge from 2022 or newer.");
  console.error(e);
}
