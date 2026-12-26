// QR codes, versions 3 to 5 with medium error correction: up to 84 characters, enough for the links on the Screens page.
const PLAN = { 3: [26, 1, 44], 4: [18, 2, 32], 5: [24, 2, 43] };  // check bytes per block, blocks, bytes in each
const EXP = [], LOG = [];
for (let i = 0, x = 1; i < 255; i++) { EXP[i] = EXP[i + 255] = x; LOG[x] = i; x = x << 1 ^ (x & 128 ? 285 : 0); }

function checks(data, n) {
  let poly = [1];
  for (let i = 0; i < n; i++) {
    const next = Array(poly.length + 1).fill(0);
    poly.forEach((p, k) => { next[k] ^= p; if (p) next[k + 1] ^= EXP[LOG[p] + i]; });
    poly = next;
  }
  const rest = [...data, ...Array(n).fill(0)];
  for (let i = 0; i < data.length; i++) if (rest[i]) { const f = LOG[rest[i]]; poly.forEach((p, k) => { rest[i + k] ^= EXP[LOG[p] + f]; }); }
  return rest.slice(data.length);
}
function coded(value, bits, poly) {  // format and version information carry their own check bits
  let rest = value << bits;
  for (let i = 31 - Math.clz32(rest); i >= bits; i--) if (rest >> i & 1) rest ^= poly << i - bits;
  return value << bits | rest;
}

export function qr(text) {  // rows of true (dark) and false
  const bytes = [...new TextEncoder().encode(text)];
  const v = +Object.keys(PLAN).find(k => bytes.length + 2 <= PLAN[k][1] * PLAN[k][2]);
  if (!v) throw new Error("too long for a QR code");
  const [ec, blocks, each] = PLAN[v], room = blocks * each, size = 17 + 4 * v;
  let bits = "0100" + bytes.length.toString(2).padStart(8, "0") + bytes.map(b => b.toString(2).padStart(8, "0")).join("");
  bits = (bits + "0000").slice(0, room * 8);
  const data = bits.padEnd(Math.ceil(bits.length / 8) * 8, "0").match(/.{8}/g).map(b => parseInt(b, 2));
  for (let k = 0; data.length < room; k++) data.push(k % 2 ? 17 : 236);
  const parts = [];
  for (let i = 0; i < blocks; i++) parts.push(data.slice(i * each, (i + 1) * each));
  const tails = parts.map(p => checks(p, ec)), stream = [];
  for (let i = 0; i < each; i++) for (const p of parts) stream.push(p[i]);
  for (let i = 0; i < ec; i++) for (const t of tails) stream.push(t[i]);

  const m = Array.from({ length: size }, () => Array(size).fill(null));
  const put = (x, y, w, h, dark) => { for (let j = y; j < y + h; j++) for (let i = x; i < x + w; i++) if (i >= 0 && j >= 0 && i < size && j < size) m[j][i] = dark; };
  for (const [x, y] of [[0, 0], [size - 7, 0], [0, size - 7]]) { put(x - 1, y - 1, 9, 9, false); put(x, y, 7, 7, true); put(x + 1, y + 1, 5, 5, false); put(x + 2, y + 2, 3, 3, true); }
  put(size - 9, size - 9, 5, 5, true); put(size - 8, size - 8, 3, 3, false); put(size - 7, size - 7, 1, 1, true);
  for (let i = 8; i < size - 8; i++) m[6][i] = m[i][6] = i % 2 === 0;
  const spots = [];  // the two copies of the format information
  for (let i = 0; i < 15; i++) {
    spots.push([i, 8, i < 6 ? i : i < 8 ? i + 1 : size - 15 + i], [i, i < 8 ? size - 1 - i : i < 9 ? 7 : 14 - i, 8]);
  }
  for (const [, x, y] of spots) m[y][x] = false;
  m[size - 8][8] = true;

  const free = m.map(row => row.map(c => c === null));
  let k = 0;
  for (let x = size - 1, up = true; x > 0; x -= 2, up = !up) {
    if (x === 6) x--;
    for (let j = 0; j < size; j++) for (const i of [x, x - 1]) {
      const y = up ? size - 1 - j : j;
      if (free[y][i]) { m[y][i] = !!(stream[k >> 3] >> 7 - (k & 7) & 1); k++; }
    }
  }
  const RULES = [(x, y) => (x + y) % 2, (x, y) => y % 2, x => x % 3, (x, y) => (x + y) % 3, (x, y) => (Math.floor(y / 2) + Math.floor(x / 3)) % 2,
    (x, y) => x * y % 2 + x * y % 3, (x, y) => (x * y % 2 + x * y % 3) % 2, (x, y) => ((x + y) % 2 + x * y % 3) % 2];
  let best;
  RULES.forEach((rule, n) => {
    const t = m.map((row, y) => row.map((c, x) => free[y][x] ? c !== (rule(x, y) === 0) : c)), f = coded(n, 10, 0x537) ^ 0x5412;  // 00 = medium
    for (const [i, x, y] of spots) t[y][x] = !!(f >> i & 1);
    const bad = penalty(t);
    if (!best || bad < best.bad) best = { bad, t };
  });
  return best.t;
}
function penalty(t) {
  const n = t.length;
  let bad = 0, dark = 0;
  for (const g of [t, t[0].map((_, x) => t.map(r => r[x]))]) for (const row of g) {
    const s = row.map(c => +c).join("");
    for (const run of s.match(/0{5,}|1{5,}/g) || []) bad += run.length - 2;
    for (let i = 0; i + 11 <= n; i++) if (["10111010000", "00001011101"].includes(s.slice(i, i + 11))) bad += 40;
  }
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    dark += t[y][x];
    if (x && y && t[y][x] === t[y - 1][x] && t[y][x] === t[y][x - 1] && t[y][x] === t[y - 1][x - 1]) bad += 3;
  }
  return bad + 10 * Math.floor(Math.abs(dark / n / n - .5) * 20);
}
