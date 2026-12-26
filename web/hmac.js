// HMAC-SHA-256. The browser's own only works on https pages, and this page comes from your PC over plain http.
const K = new Uint32Array(64), H0 = new Uint32Array(8);
for (let n = 2, k = 0; k < 64; n++) {
  let prime = true;
  for (let d = 2; d * d <= n; d++) if (n % d === 0) prime = false;
  if (!prime) continue;
  const part = x => (x - Math.floor(x)) * 4294967296;
  if (k < 8) H0[k] = part(Math.sqrt(n));
  K[k++] = part(Math.cbrt(n));
}
const turn = (x, n) => x >>> n | x << 32 - n;

function sha256(data) {
  const size = (data.length + 72) & ~63, m = new Uint8Array(size), h = H0.slice(), w = new Uint32Array(64);
  m.set(data);
  m[data.length] = 128;
  new DataView(m.buffer).setUint32(size - 4, data.length * 8);
  const v = new DataView(m.buffer);
  for (let at = 0; at < size; at += 64) {
    for (let i = 0; i < 16; i++) w[i] = v.getUint32(at + 4 * i);
    for (let i = 16; i < 64; i++) {
      const a = w[i - 15], b = w[i - 2];
      w[i] = w[i - 16] + (turn(a, 7) ^ turn(a, 18) ^ a >>> 3) + w[i - 7] + (turn(b, 17) ^ turn(b, 19) ^ b >>> 10);
    }
    let [a, b, c, d, e, f, g, z] = h;
    for (let i = 0; i < 64; i++) {
      const t = z + (turn(e, 6) ^ turn(e, 11) ^ turn(e, 25)) + (e & f ^ ~e & g) + K[i] + w[i] | 0;
      const u = (turn(a, 2) ^ turn(a, 13) ^ turn(a, 22)) + (a & b ^ a & c ^ b & c) | 0;
      z = g; g = f; f = e; e = d + t | 0; d = c; c = b; b = a; a = t + u | 0;
    }
    [a, b, c, d, e, f, g, z].forEach((x, i) => { h[i] += x; });
  }
  const out = new Uint8Array(32), o = new DataView(out.buffer);
  h.forEach((x, i) => o.setUint32(4 * i, x));
  return out;
}

export function hmac(key, text) {  // both as text; the answer in hex
  const code = new TextEncoder(), k = new Uint8Array(64), given = code.encode(key);
  k.set(given.length > 64 ? sha256(given) : given);
  const join = (a, b) => { const c = new Uint8Array(a.length + b.length); c.set(a); c.set(b, a.length); return c; };
  const inner = sha256(join(k.map(x => x ^ 0x36), code.encode(text)));
  return Array.from(sha256(join(k.map(x => x ^ 0x5c), inner)), x => x.toString(16).padStart(2, "0")).join("");
}
