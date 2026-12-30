// motor.js - Cálculo de drenaje superficial (norma 5.2-IC) y geometría. Sin dibujo ni página: se prueba con node.
const Motor = (() => {
  const hyp = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const largo = P => P.reduce((s, p, i) => i ? s + hyp(p, P[i - 1]) : 0, 0);
  const area = P => Math.abs(P.reduce((s, p, i) => { const q = P[(i + 1) % P.length]; return s + (p[0] - P[0][0]) * (q[1] - P[0][1]) - (q[0] - P[0][0]) * (p[1] - P[0][1]); }, 0)) / 2;

  // ---------------------------------------------------------------- Caudales (2.2)
  const tcCauce = (Lkm, J) => .3 * Lkm ** .76 * J ** -.19;                                  // horas
  const tdif = (L, n, J) => Math.min(40, Math.max(5, 2 * L ** .408 * n ** .312 * J ** -.209)); // minutos, con la tabla 2.2
  const Fa = (i1, t) => i1 ** (3.5287 - 2.5287 * t ** .1);
  const KA = A => A < 1 ? 1 : 1 - Math.log10(A) / 15;
  const Kt = t => 1 + t ** 1.25 / (t ** 1.25 + 14);
  const escorrentia = (P, P0) => P0 <= 0 ? 1 : P <= P0 ? 0 : (P / P0 - 1) * (P / P0 + 23) / (P / P0 + 11) ** 2;
  /** partes: [{A km2, P0 mm (ya con beta)}] */
  function racional(partes, tc, Pd, i1) {
    const A = partes.reduce((s, p) => s + p.A, 0), ka = KA(A), Id = Pd * ka / 24, I = Id * Fa(i1, tc), kt = Kt(tc);
    const CA = partes.reduce((s, p) => s + p.A * escorrentia(Pd * ka, p.P0), 0);
    return { A, tc, Id, I, Kt: kt, KA: ka, C: A ? CA / A : 0, Q: I * CA * kt / 3.6 };
  }
  /** Tiempo de concentración de una cuenca principal (2.2.2.5). Con tc <= 0,25 h pasa a flujo difuso (hasta 300 m) más cauce. */
  function tcCuenca(L, J, n) {
    J = Math.max(J, .001); const t = tcCauce(L / 1000, J);
    if (t > .25) return { t, difuso: false };
    const d = Math.min(300, L), r = L - d; return { t: tdif(d, n, J) / 60 + (r > 0 ? tcCauce(r / 1000, J) : 0), difuso: true };
  }

  // ---------------------------------------------------------------- Secciones y régimen uniforme (3.4.5)
  /** s: {f:'tri', b, h} | {f:'trap', b, b0, h} | {f:'tubo', D} | {f:'marco', B, H}; devuelve área, perímetro mojado y ancho en lámina */
  function moja(s, y) {
    if (s.f === 'tubo') { const a = 2 * Math.acos(1 - 2 * Math.min(1, Math.max(0, y / s.D))); return { S: s.D ** 2 / 8 * (a - Math.sin(a)), p: s.D * a / 2, T: s.D * Math.sin(a / 2) }; }
    if (s.f === 'marco') return { S: s.B * y, p: s.B + 2 * y, T: s.B };
    const b0 = s.f === 'trap' ? s.b0 : 0, m = (s.b - b0) / 2 / s.h; return { S: (b0 + m * y) * y, p: b0 + 2 * y * Math.sqrt(1 + m * m), T: b0 + 2 * m * y };
  }
  const alto = s => s.f === 'tubo' ? s.D : s.f === 'marco' ? s.H : s.h;
  const Qn = (s, y, J, n) => { const { S, p } = moja(s, y); return p > 0 ? S * (S / p) ** (2 / 3) * Math.sqrt(J) / n : 0; };
  function busca(f, a, b) { for (let i = 0; i < 70; i++) { const m = (a + b) / 2; f(m) < 0 ? a = m : b = m; } return (a + b) / 2; }
  /** Régimen uniforme. La capacidad es a sección llena sin entrar en carga, como pide la norma. */
  function uniforme(s, Q, J, n) {
    J = Math.max(J, 1e-6); const H = alto(s); let cap;
    if (s.f === 'tubo') { const S = Math.PI * s.D ** 2 / 4; cap = S * (s.D / 4) ** (2 / 3) * Math.sqrt(J) / n; } else cap = Qn(s, H, J, n);
    const tope = s.f === 'tubo' ? .82 * s.D : H, y = Q >= Qn(s, tope, J, n) ? H : busca(v => Qn(s, v, J, n) - Q, 0, tope);
    return { cap, y, v: Q > 0 ? Q / moja(s, y).S : 0, lleno: Q > cap };
  }
  function critico(s, Q) { const H = alto(s), g = y => { const m = moja(s, y); return m.S ** 3 / Math.max(m.T, 1e-9) - Q * Q / 9.81; }; return g(H * .999) < 0 ? H : busca(g, 0, H * .999); }

  // ---------------------------------------------------------------- ODT (4.4). Control de entrada y salida: FHWA HDS-5
  const ENT = { tubo: { K: .0098, M: 2, c: .0398, Y: .67 }, marco: { K: .026, M: 1, c: .0347, Y: .81 } };
  /** o: {s, n, J, L, num}; Q total. HE medido desde la solera a la entrada. Salida libre (sin nivel aguas abajo). */
  function odt(o, Q) {
    const { s, n, L } = o, J = Math.max(o.J, 0), H = alto(s), q = Q / (o.num || 1), S = s.f === 'tubo' ? Math.PI * H * H / 4 : s.B * s.H, k = ENT[s.f], yc = critico(s, q), x = 1.811 * q / (S * Math.sqrt(H));
    const mc = moja(s, yc), hc = yc + (q > 0 ? (q / mc.S) ** 2 / 19.62 : 0), lib = v => hc / H * 1 + k.K * v ** k.M - .5 * J, sum = v => k.c * v * v + k.Y - .5 * J;
    const e = H * (x <= 3.5 ? lib(x) : x >= 4 ? sum(x) : lib(x) + (sum(x) - lib(x)) * (x - 3.5) / .5);
    const R = s.f === 'tubo' ? H / 4 : S / (2 * (s.B + s.H)), v = q / S, sal = Math.max(0, (yc + H) / 2 + (1.5 + 19.63 * n * n * L / R ** (4 / 3)) * v * v / 19.62 - L * J);
    // El control de salida a sección llena solo es fiable cuando el conducto se acerca a llenarse
    const vale = sal >= .75 * H, u = uniforme(s, q, J, n); return { HE: Math.max(e, vale ? sal : 0), entrada: Math.max(0, e), salida: vale ? sal : null, control: vale && sal > e ? 'salida' : 'entrada', yc, yn: u.y, v: J > 0 ? u.v : q / mc.S, cap: u.cap * (o.num || 1) };
  }
  const minODT = L => L < 3 ? .6 : L < 4 ? .8 : L < 5 ? 1 : L < 10 ? 1.2 : L < 15 ? 1.5 : 1.8;  // tabla 4.1

  // ---------------------------------------------------------------- Cunetas por tramos
  /** pts: [{x,y,z,wp,wt}] con anchos vertientes de pavimento y terreno (m). Cada tramo recibe lo de aguas arriba. */
  function cuneta(pts, s, n, d) {
    const N = pts.length, T = []; for (let i = 1; i < N; i++) {
      const a = pts[i - 1], b = pts[i], L = Math.hypot(a.x - b.x, a.y - b.y), dz = a.z - b.z;
      T.push({ i, L, J: Math.abs(dz) / L, sg: dz >= 0 ? 1 : -1, Ap: L * (a.wp + b.wp) / 2, At: L * (a.wt + b.wt) / 2, w: Math.max(a.wp, a.wt) });
    }
    const paso = (t, ac) => {
      ac.Ap += t.Ap; ac.At += t.At; const r = racional([{ A: ac.Ap / 1e6, P0: d.P0p }, { A: ac.At / 1e6, P0: d.P0t }], ac.t / 3600, d.Pd, d.i1), u = uniforme(s, r.Q, t.J, n);
      Object.assign(t, { Q: r.Q, I: r.I, C: r.C, tc: ac.t / 60, y: u.y, v: u.v, cap: u.cap }); ac.t += t.L / Math.max(u.v, .1);
    };
    const cero = () => ({ Ap: 0, At: 0, t: Math.max(5, d.tdif || 5) * 60 }); let ac = cero();
    for (let i = 0; i < T.length; i++) { if (T[i].sg < 0) { ac = cero(); continue; } if (i && T[i - 1].sg < 0) ac = cero(); paso(T[i], ac); }
    ac = cero(); for (let i = T.length - 1; i >= 0; i--) { if (T[i].sg > 0) { ac = cero(); continue; } paso(T[i], ac); }
    const bajos = []; for (let k = 0; k < N; k++) { const izq = k && T[k - 1].sg > 0, der = k < N - 1 && T[k].sg < 0; if (k === 0 ? der : k === N - 1 ? izq : izq && der) bajos.push({ k, Q: (izq ? T[k - 1].Q : 0) + (der ? T[k].Q : 0) }); }
    return { T, bajos };
  }

  // ---------------------------------------------------------------- Terreno: g = {x0,y0,dx,nx,ny,z}, fila 0 al sur
  function cota(g, x, y) {
    const u = (x - g.x0) / g.dx, v = (y - g.y0) / g.dx, i = Math.floor(u), j = Math.floor(v); if (i < 0 || j < 0 || i >= g.nx - 1 || j >= g.ny - 1) return NaN;
    const a = u - i, b = v - j, k = j * g.nx + i, z = g.z; return (z[k] * (1 - a) + z[k + 1] * a) * (1 - b) + (z[k + g.nx] * (1 - a) + z[k + g.nx + 1] * a) * b;
  }
  /** Relleno de hoyos (inundación por prioridad), dirección D8 y celdas acumuladas. */
  function drena(g) {
    const { nx, ny, z } = g, N = nx * ny, f = new Float64Array(N).fill(NaN), H = [], dir = new Int32Array(N).fill(-1), orden = [];
    const mete = k => { let i = H.length; H.push(k); while (i) { const p = i - 1 >> 1; if (f[H[p]] <= f[k]) break; H[i] = H[p]; i = p; } H[i] = k; };
    const saca = () => { const r = H[0], u = H.pop(); if (H.length) { let i = 0; for (;;) { let c = 2 * i + 1; if (c >= H.length) break; if (c + 1 < H.length && f[H[c + 1]] < f[H[c]]) c++; if (f[H[c]] >= f[u]) break; H[i] = H[c]; i = c; } H[i] = u; } return r; };
    const V = (k, fn) => { const i = k % nx, j = (k - i) / nx; for (let b = -1; b < 2; b++) for (let a = -1; a < 2; a++) if ((a || b) && i + a >= 0 && i + a < nx && j + b >= 0 && j + b < ny) fn(k + b * nx + a, a && b ? Math.SQRT2 : 1); };
    const borde = k => { const i = k % nx, j = (k - i) / nx; return !i || !j || i === nx - 1 || j === ny - 1; };
    for (let k = 0; k < N; k++) { if (!isFinite(z[k])) continue; let b = borde(k); if (!b) V(k, q => { if (!isFinite(z[q])) b = true; }); if (b) { f[k] = z[k]; mete(k); } }
    while (H.length) { const k = saca(); orden.push(k); V(k, q => { if (isFinite(z[q]) && isNaN(f[q])) { f[q] = Math.max(z[q], f[k] + 1e-5); dir[q] = k; mete(q); } }); }
    for (const k of orden) { let m = 0; V(k, (q, d) => { const p = (f[k] - f[q]) / d; if (p > m) { m = p; dir[k] = q; } }); }
    const ac = new Float64Array(N).fill(1); orden.sort((a, b) => f[b] - f[a]); for (const k of orden) if (dir[k] >= 0) ac[dir[k]] += ac[k];
    return { f, dir, ac, orden, borde };
  }
  const centro = (g, k) => [g.x0 + k % g.nx * g.dx, g.y0 + Math.floor(k / g.nx) * g.dx];
  /** Cuenca vertiente al punto, ajustado a la celda con más aportación en `r` celdas. */
  function cuenca(g, D, x, y, r = 3) {
    const i0 = Math.round((x - g.x0) / g.dx), j0 = Math.round((y - g.y0) / g.dx); let k0 = -1;
    for (let j = j0 - r; j <= j0 + r; j++) for (let i = i0 - r; i <= i0 + r; i++) if (i >= 0 && j >= 0 && i < g.nx && j < g.ny && Math.hypot(i - i0, j - j0) <= r) { const k = j * g.nx + i; if (isFinite(g.z[k]) && (k0 < 0 || D.ac[k] > D.ac[k0])) k0 = k; }
    if (k0 < 0) return null;
    const M = new Uint8Array(g.nx * g.ny), L = new Float64Array(g.nx * g.ny); M[k0] = 1; let n = 0, lej = k0, b = false;
    for (let q = D.orden.length - 1; q >= 0; q--) { const k = D.orden[q]; if (k !== k0) { const d = D.dir[k]; if (d < 0 || !M[d]) continue; M[k] = 1; L[k] = L[d] + Math.hypot(k % g.nx - d % g.nx, Math.floor(k / g.nx) - Math.floor(d / g.nx)) * g.dx; } n++; if (L[k] > L[lej]) lej = k; if (D.borde(k)) b = true; }
    const cauce = []; for (let k = lej; ; k = D.dir[k]) { cauce.push([...centro(g, k), g.z[k]]); if (k === k0) break; }
    return { pts: contorno(g, M), A: n * g.dx * g.dx, L: L[lej], J: L[lej] ? Math.max(.001, (g.z[lej] - g.z[k0]) / L[lej]) : .001, cauce, punto: centro(g, k0), borde: b, celda: k0 };
  }
  function contorno(g, M) { // borde de las celdas marcadas, lazo mayor
    const { nx, ny, dx } = g, E = new Map(), m = (i, j) => i >= 0 && j >= 0 && i < nx && j < ny && M[j * nx + i], W = nx + 1, add = (a, b) => { const l = E.get(a); l ? l.push(b) : E.set(a, [b]); };
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) if (m(i, j)) { const a = j * W + i, b = a + 1, c = b + W, d = a + W; if (!m(i, j - 1)) add(a, b); if (!m(i + 1, j)) add(b, c); if (!m(i, j + 1)) add(c, d); if (!m(i - 1, j)) add(d, a); }
    let mejor = []; while (E.size) {
      const ini = E.keys().next().value, P = []; let k = ini, ant = null;
      do { const l = E.get(k); let t = 0; if (l.length > 1 && ant !== null) { const dv = k - ant, iz = dv === 1 ? W : dv === W ? -1 : dv === -1 ? -W : 1; t = Math.max(0, l.indexOf(k - iz)); } const s = l.splice(t, 1)[0]; if (!l.length) E.delete(k); P.push(k); ant = k; k = s; } while (k !== ini && E.has(k));
      const Q = P.map(k => [g.x0 + (k % W - .5) * dx, g.y0 + (Math.floor(k / W) - .5) * dx]).filter((p, i, a) => { const u = a[(i + a.length - 1) % a.length], v = a[(i + 1) % a.length]; return Math.abs((p[0] - u[0]) * (v[1] - p[1]) - (p[1] - u[1]) * (v[0] - p[0])) > 1e-9; });
      if (!mejor.length || area(Q) > area(mejor)) mejor = Q;
    }
    return mejor;
  }
  function cauces(g, D, min) { // polilíneas de la red con al menos `min` m2 aportando
    const u = min / g.dx ** 2, o = [], usado = new Uint8Array(g.nx * g.ny), ini = new Uint8Array(g.nx * g.ny).fill(1);
    for (const k of D.orden) if (D.ac[k] >= u && D.dir[k] >= 0) ini[D.dir[k]] = 0;
    for (const k0 of D.orden) if (D.ac[k0] >= u && ini[k0]) { const P = []; for (let k = k0; k >= 0; k = D.dir[k]) { P.push([...centro(g, k), k]); if (usado[k]) break; usado[k] = 1; } if (P.length > 1) o.push(P); }
    return o;
  }
  function curvas(g, eq) {
    const { nx, ny, dx, z } = g; let lo = Infinity, hi = -Infinity; for (const v of z) if (isFinite(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
    const o = []; for (let c = Math.ceil(lo / eq) * eq; c < hi; c += eq) {
      const S = new Map(), n = c + 1e-7, une = (a, b) => { for (const [p, q] of [[a, b], [b, a]]) { const l = S.get(p); l ? l.push(q) : S.set(p, [q]); } };
      for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
        const k = j * nx + i, a = z[k], b = z[k + 1], d = z[k + nx], e = z[k + nx + 1]; if (!(isFinite(a) && isFinite(b) && isFinite(d) && isFinite(e))) continue;
        const h = 2 * k, v = 2 * k + 1, q = []; if (a > n !== b > n) q.push(h); if (b > n !== e > n) q.push(2 * (k + 1) + 1); if (d > n !== e > n) q.push(2 * (k + nx)); if (a > n !== d > n) q.push(v);
        if (q.length === 2) une(q[0], q[1]); else if (q.length === 4) { const m = (a + b + d + e) / 4 > n; if (m === a > n) { une(q[0], q[1]); une(q[2], q[3]); } else { une(q[0], q[3]); une(q[1], q[2]); } }
      }
      const pt = e => { const k = e >> 1, i = k % nx, j = (k - i) / nx, w = e & 1 ? k + nx : k + 1, t = (n - z[k]) / (z[w] - z[k]); return e & 1 ? [g.x0 + i * dx, g.y0 + (j + t) * dx] : [g.x0 + (i + t) * dx, g.y0 + j * dx]; };
      const sigue = e => { const P = [e]; for (;;) { const l = S.get(e); if (!l?.length) break; const s = l.pop(), m = S.get(s); m.splice(m.indexOf(e), 1); P.push(s); e = s; } return P; };
      for (const [e, l] of S) if (l.length === 1) { const P = sigue(e); if (P.length > 3) o.push({ z: c, p: P.map(pt) }); }
      for (const [e, l] of S) if (l.length) { const P = sigue(e); if (P.length > 3) o.push({ z: c, p: P.map(pt) }); }
    }
    return o;
  }
  function leeASC(t) {
    const h = {}, L = t.split(/\r?\n/); let i = 0; for (; i < L.length; i++) { const m = L[i].trim().match(/^([A-Za-z_]+)\s+(\S+)$/); if (!m) break; h[m[1].toLowerCase()] = +m[2].replace(',', '.'); }
    const nx = h.ncols, ny = h.nrows, dx = h.cellsize; if (!nx || !ny || !dx) throw Error('no parece un archivo ASC: faltan ncols, nrows o cellsize');
    if (dx < .01) throw Error('el terreno está en grados; pásalo a UTM'); const z = new Float32Array(nx * ny), v = L.slice(i).join(' ').trim().split(/\s+/); if (v.length < nx * ny) throw Error(`faltan datos: hay ${v.length} cotas y se esperan ${nx * ny}`);
    for (let j = 0; j < ny; j++) for (let c = 0; c < nx; c++) { const q = +v[j * nx + c]; z[(ny - 1 - j) * nx + c] = q === h.nodata_value ? NaN : q; }
    return { nx, ny, dx, z, x0: h.xllcenter ?? h.xllcorner + dx / 2, y0: h.yllcenter ?? h.yllcorner + dx / 2 };
  }

  // ---------------------------------------------------------------- Geometría de edición
  function corte(a, b, c, d) { const x = b[0] - a[0], y = b[1] - a[1], u = d[0] - c[0], v = d[1] - c[1], k = x * v - y * u; if (Math.abs(k) < 1e-12) return null; const t = ((c[0] - a[0]) * v - (c[1] - a[1]) * u) / k, s = ((c[0] - a[0]) * y - (c[1] - a[1]) * x) / k; return t >= -1e-9 && t <= 1 + 1e-9 && s >= -1e-9 && s <= 1 + 1e-9 ? { t, s, p: [a[0] + t * x, a[1] + t * y] } : null; }
  function cerca(p, a, b) { const x = b[0] - a[0], y = b[1] - a[1], l = x * x + y * y, t = l ? Math.max(0, Math.min(1, ((p[0] - a[0]) * x + (p[1] - a[1]) * y) / l)) : 0, q = [a[0] + t * x, a[1] + t * y]; return { t, q, d: hyp(p, q) }; }
  function paralela(P, d, cerrada) { // + a la izquierda
    const n = P.length, N = []; for (let i = 0; i < (cerrada ? n : n - 1); i++) { const a = P[i], b = P[(i + 1) % n], l = hyp(a, b) || 1; N.push([-(b[1] - a[1]) / l, (b[0] - a[0]) / l]); }
    return P.map((p, i) => { const u = cerrada ? N[(i + n - 1) % n] : N[i - 1] || N[i], v = N[i] || N[N.length - 1], x = u[0] + v[0], y = u[1] + v[1], q = Math.max(.25, (x * x + y * y) / 2); return [p[0] + d * x / q, p[1] + d * y / q]; });
  }
  /** Quita de P el trozo señalado, entre los cortes con las demás líneas (lista de polilíneas). */
  function recorta(P, cerrada, otras, p) {
    const Q = cerrada ? [...P, P[0]] : P, s = [0]; for (let i = 1; i < Q.length; i++) s.push(s[i - 1] + hyp(Q[i], Q[i - 1])); const C = []; let m = { d: Infinity }, tot = s[s.length - 1];
    for (let i = 1; i < Q.length; i++) { const c = cerca(p, Q[i - 1], Q[i]); if (c.d < m.d) m = { d: c.d, s: s[i - 1] + c.t * (s[i] - s[i - 1]) }; for (const O of otras) for (let j = 1; j < O.length; j++) { const k = corte(Q[i - 1], Q[i], O[j - 1], O[j]); if (k) C.push(s[i - 1] + k.t * (s[i] - s[i - 1])); } }
    C.sort((a, b) => a - b); const X = C.filter((v, i) => v > 1e-6 && v < tot - 1e-6 && (!i || v - C[i - 1] > 1e-6)); if (!X.length || cerrada && X.length < 2) return null;
    const en = v => { let i = 1; while (i < s.length - 1 && s[i] < v) i++; const t = (v - s[i - 1]) / (s[i] - s[i - 1]); return [Q[i - 1][0] + t * (Q[i][0] - Q[i - 1][0]), Q[i - 1][1] + t * (Q[i][1] - Q[i - 1][1])]; }, trozo = (a, b) => [en(a), ...Q.filter((_, i) => s[i] > a + 1e-6 && s[i] < b - 1e-6), en(b)];
    const a = X.filter(v => v < m.s).pop(), b = X.find(v => v > m.s);
    if (cerrada) return a != null && b != null ? [[...trozo(b, tot), ...trozo(0, a).slice(1)]] : [trozo(X[0], X[X.length - 1])];
    return [a != null && trozo(0, a), b != null && trozo(b, tot)].filter(Boolean);
  }

  // ---------------------------------------------------------------- DXF
  const ACI = [[255, 0, 0], [255, 255, 0], [0, 255, 0], [0, 255, 255], [0, 0, 255], [255, 0, 255], [255, 255, 255], [128, 128, 128], [192, 192, 192]];
  const EXT = { 30: [255, 127, 0], 40: [255, 191, 0], 94: [0, 127, 0], 140: [0, 191, 255], 150: [0, 127, 255], 34: [153, 76, 0], 254: [214, 214, 214] };
  const aci = c => { const v = [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)); let m = 7, d = Infinity; for (const [k, q] of [...ACI.map((q, i) => [i + 1, q]), ...Object.entries(EXT)]) { const e = q.reduce((s, w, i) => s + (w - v[i]) ** 2, 0); if (e < d) { d = e; m = +k; } } return m; };
  const hexa = n => '#' + (ACI[n - 1] || EXT[n] || [200, 200, 200]).map(v => v.toString(16).padStart(2, '0')).join('');
  /** capas: [{n,c,v,b}]; ents: [{t:'pl',capa,pts,cer}|{t:'circ',capa,c,r}|{t:'txt',capa,p,h,s,a}]. DXF R12, que abren todos los CAD. */
  function dxf(capas, ents) {
    const o = [], w = (...a) => { for (let i = 0; i < a.length; i += 2) o.push(a[i], a[i + 1]); }, f = v => (+v || 0).toFixed(4), nom = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase().replace(/[^A-Z0-9_-]+/g, '_'), tx = s => String(s).replace(/[^\x20-\x7e]/g, c => c === 'Ø' ? '%%c' : c === '°' ? '%%d' : c === '²' ? '2' : c === '³' ? '3' : c.normalize('NFD').replace(/[^\x20-\x7e]/g, '')).slice(0, 250);
    w(0, 'SECTION', 2, 'HEADER', 9, '$ACADVER', 1, 'AC1009', 0, 'ENDSEC', 0, 'SECTION', 2, 'TABLES', 0, 'TABLE', 2, 'LTYPE', 70, 1, 0, 'LTYPE', 2, 'CONTINUOUS', 70, 0, 3, '', 72, 65, 73, 0, 40, '0.0', 0, 'ENDTAB', 0, 'TABLE', 2, 'LAYER', 70, capas.length);
    for (const c of capas) w(0, 'LAYER', 2, nom(c.n), 70, c.b ? 4 : 0, 62, (c.v === false ? -1 : 1) * aci(c.c), 6, 'CONTINUOUS');
    w(0, 'ENDTAB', 0, 'ENDSEC', 0, 'SECTION', 2, 'ENTITIES');
    for (const e of ents) {
      const k = nom(e.capa);
      if (e.t === 'pl') { const tr = e.pts.some(p => p[2]); w(0, 'POLYLINE', 8, k, 66, 1, 10, '0.0', 20, '0.0', 30, '0.0', 70, (e.cer ? 1 : 0) + (tr ? 8 : 0)); for (const p of e.pts) w(0, 'VERTEX', 8, k, 10, f(p[0]), 20, f(p[1]), 30, f(p[2]), 70, tr ? 32 : 0); w(0, 'SEQEND', 8, k); }
      else if (e.t === 'circ') w(0, 'CIRCLE', 8, k, 10, f(e.c[0]), 20, f(e.c[1]), 30, '0.0', 40, f(e.r));
      else w(0, 'TEXT', 8, k, 10, f(e.p[0]), 20, f(e.p[1]), 30, '0.0', 40, f(e.h), 1, tx(e.s), 50, f(e.a || 0));
    }
    w(0, 'ENDSEC', 0, 'EOF'); return o.join('\r\n') + '\r\n';
  }
  function leeDXF(t) {
    if (t.startsWith('AutoCAD Binary')) throw Error('es un DXF binario; guárdalo como DXF de texto');
    const L = t.split(/\r?\n/), G = []; for (let i = 0; i + 1 < L.length; i += 2) G.push([+L[i], L[i + 1].trim()]); if (!G.some(g => g[0] === 2 && g[1] === 'ENTITIES')) throw Error('no se encuentran entidades de DXF');
    const capas = new Map(), ents = []; let sec = '', e = null, pol = null, saltadas = 0;
    const cierra = () => {
      if (!e) return; const g = e.g, v = (c, d = 0) => { const q = g.find(x => x[0] === c); return q ? +q[1] : d; }, s = c => g.find(x => x[0] === c)?.[1] ?? '', capa = s(8) || '0';
      if (sec === 'TABLES') { if (e.t === 'LAYER') capas.set(s(2), { n: s(2), c: hexa(Math.abs(v(62, 7))), v: v(62, 7) >= 0, b: false }); }
      else if (sec === 'ENTITIES' && v(67) !== 1) { // 67 = 1: presentación en papel, no va en el modelo
        const arco = (cx, cy, r, a, b) => { if (b <= a) b += 360; const n = Math.max(2, Math.ceil((b - a) / 4)); return Array.from({ length: n + 1 }, (_, i) => { const w = (a + (b - a) * i / n) * Math.PI / 180; return [cx + r * Math.cos(w), cy + r * Math.sin(w)]; }); };
        if (e.t === 'LINE') ents.push({ t: 'pl', capa, pts: [[v(10), v(20), v(30)], [v(11), v(21), v(31)]] });
        else if (e.t === 'LWPOLYLINE') { const P = [], z = v(38); for (const [c, x] of g) if (c === 10) P.push([+x, 0, z]); else if (c === 20 && P.length) P[P.length - 1][1] = +x; if (P.length > 1) ents.push({ t: 'pl', capa, pts: P, cer: !!(v(70) & 1) }); }
        else if (e.t === 'POLYLINE') { pol = v(70) & 80 ? null : { t: 'pl', capa, pts: [], cer: !!(v(70) & 1), z: v(30) }; if (!pol) saltadas++; } else if (e.t === 'VERTEX') pol?.pts.push([v(10), v(20), v(30) || pol.z]); else if (e.t === 'SEQEND') { if (pol?.pts.length > 1) ents.push(pol); pol = null; }
        else if (e.t === 'CIRCLE') ents.push({ t: 'circ', capa, c: [v(10), v(20)], r: v(40) }); else if (e.t === 'ARC') ents.push({ t: 'pl', capa, pts: arco(v(10), v(20), v(40), v(50), v(51)) });
        else if (e.t === 'TEXT' || e.t === 'MTEXT') ents.push({ t: 'txt', capa, p: [v(10), v(20)], h: v(40, 2.5), a: v(50), s: s(1).replace(/\\P/g, ' ').replace(/\\[A-Za-z][^;]*;|[{}]/g, '').replace(/%%c/gi, 'Ø').replace(/%%d/gi, '°') });
        else if (e.t !== 'ENDSEC') saltadas++;
      }
      e = null;
    };
    for (let i = 0; i < G.length; i++) { const [c, x] = G[i]; if (c === 0) { cierra(); if (x === 'SECTION') { sec = G[i + 1]?.[1]; i++; } else if (x === 'ENDSEC') sec = ''; else e = { t: x, g: [] }; } else e?.g.push([c, x]); } cierra();
    for (const q of ents) if (!capas.has(q.capa)) capas.set(q.capa, { n: q.capa, c: '#d8d8d8', v: true, b: false }); const uso = new Set(ents.map(q => q.capa)); return { capas: [...capas.values()].filter(c => uso.has(c.n)), ents, saltadas };
  }
  return { hyp, largo, area, tcCauce, tdif, Fa, KA, Kt, escorrentia, racional, tcCuenca, moja, alto, uniforme, critico, odt, minODT, cuneta, cota, drena, cuenca, cauces, curvas, leeASC, centro, corte, cerca, paralela, recorta, dxf, leeDXF };
})();
if (typeof module !== 'undefined') module.exports = Motor;
