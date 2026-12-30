'use strict';
const $ = s => document.querySelector(s), esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const n = (v, d = 2) => Number(v).toLocaleString('es-ES', { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: 'always' }).replace(/^-/, '−');
const leeN = s => { s = String(s).trim().replace('−', '-'); if (!s) return null; if (s.includes(',')) s = s.replace(/\./g, '').replace(',', '.'); const v = Number(s); return Number.isFinite(v) ? v : NaN; };
const pkT = p => { const k = Math.floor((p + 5e-4) / 1000), r = p - k * 1000; return `${k}+${r.toFixed(Math.abs(r - Math.round(r)) < 5e-4 ? 0 : 3).padStart(Math.abs(r - Math.round(r)) < 5e-4 ? 3 : 7, '0').replace('.', ',')}`; };
const RMIN = { 40: 50, 50: 85, 60: 130, 70: 190, 80: 265, 90: 350, 100: 450 }, SEC = { 40: [3.5, 1, .5], 50: [3.5, 1, .5], 60: [3.5, 1.5, .75], 70: [3.5, 1.5, .75], 80: [3.5, 1.5, 1], 90: [3.5, 1.5, 1], 100: [3.5, 2.5, 1] };
const PASOS = ['Terreno', 'Planta', 'Alzado', 'Tierras', 'Drenaje', 'Planos'];
const CLAVE = 'trazado31ic';

/* ---- estado ---- */
const nuevo = () => ({ vp: 60, vertices: [], rasante: null, dren: null, tipo: { carril: 3.5, arcen: 1.5, berma: .75, cuneta: 1.5, firme: .55, tierra: .3, vehiculo: 10.1, desmonte: 1, terraplen: 1.5, bombeo: 2 }, paso: 20, cp: 1, datos: { titulo: '', centro: 'Máster ICCP - ULPGC', asignatura: '', autor: '', fecha: '', cartografia: '', sistema: 'REGCAN95 UTM 28N', equidistancia: 5 } });
let S = nuevo(), paso = 0, T = null, P = null, A = null, C = null, errP = '', errA = '', errC = '', capas = null, fich = null, docs = [], sel = 0, modo = '', ocupado = '', listo = false;
const guardaLocal = () => { try { localStorage.setItem(CLAVE, JSON.stringify(S)); } catch { } };
/* el archivo del terreno se conserva en este navegador */
const bd = (m, f) => new Promise(r => { try { const q = indexedDB.open(CLAVE, 1); q.onupgradeneeded = () => q.result.createObjectStore('t'); q.onerror = () => r(null); q.onsuccess = () => { try { const o = q.result.transaction('t', m).objectStore('t'), x = f(o); x.onsuccess = () => r(x.result); x.onerror = () => r(null); } catch { r(null); } }; } catch { r(null); } });

/* ---- motor ---- */
const base = new URLSearchParams(location.search).get('base');
const W = new Worker('worker.js?v=4' + (base ? '&base=' + encodeURIComponent(base) : '')), esp = new Map(); let idn = 0;
W.onmessage = ({ data: d }) => {
  if (d.paso) return avisa(d.paso);
  if (d.fallo) return avisa(`No se ha podido arrancar el motor de cálculo: ${d.fallo}. Comprueba la conexión y recarga la página.`, true);
  if (d.listo) { listo = true; return arranca(); }
  const p = esp.get(d.id); esp.delete(d.id); p && (d.error ? p[1](Error(d.error)) : p[0](d.ok));
};
W.onerror = e => avisa('No se ha podido arrancar el motor de cálculo. Recarga la página. ' + (e.message || ''), true);
const pide = (fn, arg, archivo) => new Promise((a, b) => { esp.set(++idn, [a, b]); W.postMessage({ id: idn, fn, arg, archivo }); });
function avisa(t, fijo) { ocupado = t || ''; const e = $('#estado'); e.textContent = ocupado; e.className = t && !fijo ? 't' : ''; }
async function conAviso(t, f) { avisa(t); document.querySelectorAll('#panel button').forEach(b => b.disabled = true); try { return await f(); } finally { avisa(''); } }

/* recálculo de la planta y del alzado: solo se envía el último cambio */
let vivo = false, pend = false;
async function recalcula() {
  guardaLocal(); C = null; docs = []; if (paso > 3) { paso = 3; pinta(); } if (!listo || !T) return; if (vivo) { pend = true; return; } vivo = true;
  do {
    pend = false; errP = errA = '';
    if (S.vertices.length < 2) { P = A = null; errP = ''; continue; }
    try { P = await pide('planta', { vertices: S.vertices, vp: S.vp, carril: S.tipo.carril || 3.5 }); } catch (e) { P = A = null; errP = e.message; continue; }
    if (S.rasante && P.zt) {
      ajustaRasante();
      try { A = await pide('alzado', { rasante: S.rasante }); } catch (e) { A = null; errA = e.message; }
    } else A = null;
  } while (pend);
  vivo = false; if (!enfoca()) pinta(); else { pintaNorma(); pasos(); } dibuja();
}
const enfoca = () => arrastre || $('#panel').contains(document.activeElement) && /INPUT|SELECT/.test(document.activeElement.tagName) && !cambiado;
let cambiado = false;
function ajustaRasante() { // los extremos siguen al eje y al terreno
  const r = S.rasante, L = P.longitud; r.sort((a, b) => a.pk - b.pk); const i = r.slice(1, -1).filter(v => v.pk > 20 && v.pk < L - 20);
  S.rasante = [{ pk: 0, z: S.libre ? r[0].z : P.zt[0], Kv: null }, ...i, { pk: L, z: S.libre ? r.at(-1).z : P.zt.at(-1), Kv: null }];
}

/* ---- drenaje: la mesa vive en un marco del mismo sitio y guarda su dibujo en S.dren ---- */
window.PuenteDrenaje = { guarda(d) { S.dren = d; docs = []; avD = ''; guardaLocal(); } };
let marco = null, dadoA = null;
const abreMarco = () => marco ??= new Promise((ok, mal) => { const f = $('#dren'); f.onload = () => f.contentWindow.Drenaje ? ok(f.contentWindow.Drenaje) : mal(Error('no se ha podido abrir la mesa de drenaje')); f.src = 'drenaje/?v=4'; }).catch(e => { marco = null; throw e; });
async function llevaDatos() { const D = await abreMarco(); if (dadoA !== C) { const c = C, r = await pide('drenaje', {}); if (c !== C) return D; D.recibe({ ...r, sintetico: !!T.sintetico }, S.dren); dadoA = c; } return D; }
async function irDrenaje() { try { await llevaDatos(); } catch (e) { errC = e.message; ve(3); } }
async function resumenDren() { if (!S.dren?.ents?.length) return null; const r = (await llevaDatos()).resumen(); if (r?.motivo) { avD = `El drenaje no se ha incluido: ${r.motivo}.`; return null; } return r; }

/* ---- arranque y archivos ---- */
async function arranca() {
  let s = null; try { s = JSON.parse(localStorage.getItem(CLAVE)); } catch { }
  if (s?.vertices) S = mezcla(s);
  const f = await bd('readonly', o => o.get('fichero'));
  if (f && s) { try { await conAviso('Recuperando el terreno…', async () => { fich = f; if (f.op) await pide('capas', {}, f).then(c => capas = c).catch(() => { }); T = await pide('terreno', f.op || {}, f); T.nombre = f.rotulo; }); encuadra(); await recalcula(); ve(S.vertices.length > 1 ? 1 : 0); return; } catch { fich = null; capas = null; } }
  await ejemplo(!s?.vertices?.length);
}
const mezcla = s => { const b = nuevo(); return { ...b, ...s, vp: RMIN[s.vp] ? s.vp : 60, vertices: (s.vertices || []).filter(v => isFinite(v.x) && isFinite(v.y)), tipo: { ...b.tipo, ...(s.tipo?.tierra == null && s.tipo ? { tierra: 0, vehiculo: 0 } : {}), ...s.tipo }, datos: { ...b.datos, ...s.datos } }; };
async function ejemplo(limpio) {
  await conAviso('Creando el terreno de ejemplo…', async () => { const r = await pide('terreno_ejemplo', {}); T = r; if (limpio) { S.dren = null; S.vertices = r.vertices.map(v => ({ ...v })); S.rasante = null; } });
  fich = null; capas = null; encuadra(); await recalcula(); ve(limpio ? 1 : 0);
}
async function abreTerreno(file) {
  const ext = file.name.split('.').pop().toLowerCase();
  if (ext === 'dwg') { errT = 'El DWG es un formato cerrado. Guárdalo como DXF desde tu programa de CAD y ábrelo aquí.'; return pinta(); }
  if (!['asc', 'txt', 'tif', 'tiff', 'dxf', 'dgn'].includes(ext)) { errT = 'Ese formato no se reconoce. Usa ASC, GeoTIFF, DXF o DGN.'; return pinta(); }
  errT = ''; const f = { nombre: 'terreno.' + ext, rotulo: file.name, datos: await file.arrayBuffer() };
  try {
    if (ext === 'dxf' || ext === 'dgn') { capas = await conAviso('Leyendo las capas del archivo…', () => pide('capas', {}, f)); fich = f; }
    else { const r = await conAviso('Leyendo el terreno…', () => pide('terreno', {}, f)); r.nombre = file.name; capas = null; fich = f; await terrenoNuevo(r); }
  } catch (e) { errT = e.message; }
  pinta();
}
let errT = '';
async function terrenoNuevo(r) {
  T = r; bd('readwrite', o => o.put(fich, 'fichero')); encuadra();
  const g = T.rej, dentro = v => v.x > g.x0 && v.y > g.y0 && v.x < g.x0 + g.dx * g.nx && v.y < g.y0 + g.dx * g.ny;
  if (S.vertices.length && !S.vertices.every(dentro)) { S.dren = null; S.vertices = []; S.rasante = null; }
  await recalcula(); pinta();
}
async function creaMalla() {
  const q = c => [...document.querySelectorAll(`[data-${c}]:checked`)].map(e => e.dataset[c]), op = { capas: q('cur'), puntos: q('pun'), malla: leeN($('#malla').value) || 2, lejos: leeN($('#lejos').value) || 60 };
  capas.forEach(c => { c.curva = op.capas.includes(c.capa); c.punto = op.puntos.includes(c.capa); });
  try { errT = ''; fich.op = op; const r = await conAviso('Creando el terreno a partir de las curvas…', () => pide('terreno', { ...op }, fich)); r.nombre = fich.rotulo; await terrenoNuevo(r); } catch (e) { errT = e.message; } pinta();
}

/* ---- vista ---- */
const cv = $('#mapa'), cx = cv.getContext('2d'); let vm = { x: 0, y: 0, e: 1 }, sombra = null, arrastre = null, W_ = 0, H_ = 0;
function encuadra() {
  if (!T) return; const g = T.rej; let b = [g.x0, g.y0, g.x0 + g.dx * g.nx, g.y0 + g.dx * g.ny];
  if (S.vertices.length > 1) { const X = S.vertices.map(v => v.x), Y = S.vertices.map(v => v.y); b = [Math.min(...X) - 120, Math.min(...Y) - 120, Math.max(...X) + 120, Math.max(...Y) + 120]; }
  tam(); vm.e = Math.min(W_ / (b[2] - b[0]), H_ / (b[3] - b[1])) * .96; vm.x = (b[0] + b[2]) / 2; vm.y = (b[1] + b[3]) / 2; haceSombra(); dibuja();
}
function tam() { const r = $('#lienzo').getBoundingClientRect(), d = devicePixelRatio || 1; W_ = r.width; H_ = r.height; if (cv.width !== Math.round(W_ * d) || cv.height !== Math.round(H_ * d)) { cv.width = Math.round(W_ * d); cv.height = Math.round(H_ * d); } cx.setTransform(d, 0, 0, d, 0, 0); }
new ResizeObserver(() => { tam(); dibuja(); }).observe($('#lienzo'));
const aP = (x, y) => [W_ / 2 + (x - vm.x) * vm.e, H_ / 2 - (y - vm.y) * vm.e], aM = (px, py) => [vm.x + (px - W_ / 2) / vm.e, vm.y - (py - H_ / 2) / vm.e];
function haceSombra() {
  const { nx, ny, dx, z } = T.rej, c = document.createElement('canvas'); c.width = nx; c.height = ny; const k = c.getContext('2d'), im = k.createImageData(nx, ny);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const q = j * nx + i, o = ((ny - 1 - j) * nx + i) * 4, a = z[q], b = z[j * nx + Math.min(i + 1, nx - 1)], d = z[Math.min(j + 1, ny - 1) * nx + i]; if (a == null) continue;
    const u = ((b ?? a) - a) / dx * 2, v = ((d ?? a) - a) / dx * 2, l = (.707 * (u - v) * .75 + .75) / Math.hypot(u, v, 1), t = (a - T.zmin) / (T.zmax - T.zmin + 1e-9), s = Math.max(.62, Math.min(1.1, .3 + l));
    im.data[o] = (226 + 22 * t) * s; im.data[o + 1] = (234 + 4 * t) * s; im.data[o + 2] = (218 - 8 * t) * s; im.data[o + 3] = 255;
  } k.putImageData(im, 0, 0); sombra = c;
}
const cota = (x, y) => { const g = T.rej, i = Math.round((x - g.x0) / g.dx), j = Math.round((y - g.y0) / g.dx); return i < 0 || j < 0 || i >= g.nx || j >= g.ny ? null : g.z[j * g.nx + i]; };
const FU = 'Barlow,Bahnschrift,sans-serif';
function linea(pts, col, an, dash = []) { cx.beginPath(); pts.forEach((p, i) => i ? cx.lineTo(p[0], p[1]) : cx.moveTo(p[0], p[1])); cx.strokeStyle = col; cx.lineWidth = an; cx.setLineDash(dash); cx.stroke(); cx.setLineDash([]); }
function rot(t, x, y, col = '#2c3236', al = 'left', px = 13, peso = 400) { cx.font = `${peso} ${px}px ${FU}`; cx.textAlign = al; cx.textBaseline = 'middle'; cx.lineWidth = 4; cx.strokeStyle = '#ffffffd9'; cx.lineJoin = 'round'; cx.strokeText(t, x, y); cx.fillStyle = col; cx.fillText(t, x, y); }
let cola = 0; const dibuja = () => { if (!cola) cola = requestAnimationFrame(() => { cola = 0; tam(); cx.clearRect(0, 0, W_, H_); if (!T) return; paso === 2 ? dibPerfil() : paso === 3 && C ? dibSeccion() : dibMapa(); }); };
function dibMapa() {
  const g = T.rej, [x0, y0] = aP(g.x0 - g.dx / 2, g.y0 + g.dx * (g.ny - .5)); cx.imageSmoothingEnabled = true; if (sombra) cx.drawImage(sombra, x0, y0, g.nx * g.dx * vm.e, g.ny * g.dx * vm.e);
  for (const [z, L] of T.curvas) { const m = Math.abs(z / T.eq % 5) < .01 || Math.abs(z / T.eq % 5) > 4.99; if (!m && T.eq * vm.e < 1) continue; cx.beginPath(); for (const c of L) for (let i = 0; i < c.length; i += 2) { const p = aP(c[i], c[i + 1]); i ? cx.lineTo(...p) : cx.moveTo(...p); } cx.strokeStyle = '#9a6a3a'; cx.lineWidth = m ? 1.1 : .45; cx.stroke(); }
  for (const [z, L] of T.curvas) if (Math.abs(z / T.eq % 5) < .01) for (const c of L) if (c.length > 60) { const i = c.length >> 2 << 1, p = aP(c[i], c[i + 1]); rot(n(z, z % 1 ? 1 : 0), ...p, '#7a5128', 'center', 11); }
  const v = S.vertices.map(q => aP(q.x, q.y)); if (v.length > 1) linea(v, '#5b656b', 1, [6, 5]);
  if (C) for (const k of [0, 1]) linea(C.S.map(s => aP(...s.pie[k])), '#5b656b', 1);
  if (P) {
    const p = P.x.map((x, i) => aP(x, P.y[i])), a = Math.max(5, 10 * vm.e); linea(p, '#2c3236', a); linea(p, '#fff', Math.max(1, a * .06), a > 9 ? [a * .5, a * .8] : []); if (a <= 9) linea(p, '#c8102e', 2.4);
    for (const [s, x, y, th] of P.marcas) { const [q, r] = aP(x, y), u = Math.sin(th), w = Math.cos(th), l = a / 2 + 5; if (s % 500 && vm.e < .25) continue; linea([[q, r], [q + u * l, r + w * l]], '#2c3236', 1.5); if (vm.e > .5 || !(s % 200)) rot(pkT(s), q + u * (l + 20), r + w * (l + 10), '#2c3236', 'center', 12, 600); }
  }
  v.forEach((q, i) => { cx.beginPath(); cx.arc(q[0], q[1], i === sel ? 9 : 7, 0, 7); cx.fillStyle = i === sel ? '#f2a900' : '#fff'; cx.fill(); cx.strokeStyle = '#2c3236'; cx.lineWidth = 2; cx.stroke(); rot(`V${i}`, q[0] + 13, q[1] - 12, '#2c3236', 'left', 14, 600); });
}
/* perfil */
let pf = null;
function dibPerfil() {
  cx.fillStyle = '#fff'; cx.fillRect(0, 0, W_, H_); if (!P?.zt) return rot(errP || P?.aviso || 'Define antes el eje en el paso Planta.', W_ / 2, H_ / 2, '#2c3236', 'center', 16);
  const zs = [...P.zt, ...(S.rasante || []).map(r => r.z)], lo = Math.min(...zs), hi = Math.max(...zs), m = Math.max(4, (hi - lo) * .15); if (!arrastre || !pf) pf = { z0: lo - m, z1: hi + m };
  const l = 52, b = 44, X = s => l + (W_ - l - 20) * s / P.longitud, Y = z => H_ - b - (H_ - b - 64) * (z - pf.z0) / (pf.z1 - pf.z0); Object.assign(pf, { l, b, X, Y });
  const dz = [1, 2, 5, 10, 20, 50, 100].find(d => (pf.z1 - pf.z0) / d <= 9) || 200, ds = [50, 100, 200, 250, 500, 1000, 2000, 5000].find(d => P.longitud / d <= W_ / 90) || 10000;
  for (let z = Math.ceil(pf.z0 / dz) * dz; z < pf.z1; z += dz) { linea([[l, Y(z)], [W_ - 20, Y(z)]], '#dfe4e0', 1); rot(n(z, 0), l - 8, Y(z), '#5b656b', 'right', 12); }
  for (let s = 0; s <= P.longitud; s += ds) { linea([[X(s), 64], [X(s), H_ - b]], '#dfe4e0', 1); rot(pkT(s), X(s), H_ - b + 14, '#5b656b', 'center', 12); }
  if (A) for (const [sg, col] of [[-1, '#d9a066b0'], [1, '#8fb573b0']]) { cx.beginPath(); P.f.forEach((s, i) => { const y = Y(sg < 0 ? Math.min(A.z[i], P.zt[i]) : Math.max(A.z[i], P.zt[i])); i ? cx.lineTo(X(s), y) : cx.moveTo(X(s), y); }); for (let i = P.f.length - 1; i >= 0; i--) cx.lineTo(X(P.f[i]), Y(P.zt[i])); cx.fillStyle = col; cx.fill(); }
  linea(P.f.map((s, i) => [X(s), Y(P.zt[i])]), '#7a5128', 1.6);
  for (const e of P.elementos) if (e.tipo !== 'recta') { cx.fillStyle = e.tipo === 'circular' ? '#00529b' : '#7fa8cd'; cx.fillRect(X(e.pk), H_ - 16, X(e.pk + e.L) - X(e.pk), 7); if (e.tipo === 'circular' && X(e.L) - X(0) > 50) rot('R ' + n(Math.abs(e.R), 0), X(e.pk + e.L / 2), H_ - 12, '#00529b', 'center', 12, 600); }
  if (S.rasante) {
    linea(S.rasante.map(r => [X(r.pk), Y(r.z)]), '#5b656b', 1, [5, 5]); if (A) linea(P.f.map((s, i) => [X(s), Y(A.z[i])]), '#c8102e', 2.6);
    S.rasante.forEach((r, i) => { const q = S.rasante[i + 1]; if (q && X(q.pk) - X(r.pk) > 54) rot(n((q.z - r.z) / (q.pk - r.pk) * 100) + ' %', X((r.pk + q.pk) / 2), Y((r.z + q.z) / 2) - 18, '#a50d25', 'center', 13, 600); cx.beginPath(); cx.arc(X(r.pk), Y(r.z), i === sel ? 9 : 7, 0, 7); cx.fillStyle = i === sel ? '#f2a900' : '#fff'; cx.fill(); cx.lineWidth = 2; cx.strokeStyle = '#2c3236'; cx.stroke(); });
  }
}
/* sección */
function dibSeccion() {
  cx.fillStyle = '#fff'; cx.fillRect(0, 0, W_, H_); const s = C.S[C.i], hs = H_ * .58, xs = s.o, zs = [...s.z, ...s.pol.map(p => p[1])], z0 = Math.min(...zs), z1 = Math.max(...zs), e = Math.min((W_ - 40) / (xs.at(-1) - xs[0]), (hs - 110) / Math.max(3, z1 - z0)), mx = (xs[0] + xs.at(-1)) / 2, X = o => W_ / 2 + (o - mx) * e, Y = z => 74 + (hs - 110) / 2 - (z - (z0 + z1) / 2) * e;
  const te = o => { let i = xs.findIndex(v => v >= o); if (i < 0) i = xs.length - 1; if (i < 1) i = 1; return s.z[i - 1] + (s.z[i] - s.z[i - 1]) * (o - xs[i - 1]) / (xs[i] - xs[i - 1]); }, po = o => { const p = s.pol; let i = p.findIndex(v => v[0] >= o); if (i < 0) i = p.length - 1; if (i < 1) i = 1; const a = p[i - 1], b = p[i]; return b[0] === a[0] ? a[1] : a[1] + (b[1] - a[1]) * (o - a[0]) / (b[0] - a[0]); };
  const a = s.pol[0][0], b = s.pol.at(-1)[0], N = 160; for (const [sg, col] of [[-1, '#d9a066b0'], [1, '#8fb573b0']]) { cx.beginPath(); for (let i = 0; i <= N; i++) { const o = a + (b - a) * i / N, t = te(o), q = po(o); cx.lineTo(X(o), Y(sg < 0 ? Math.min(t, q) : Math.max(t, q))); } for (let i = N; i >= 0; i--) { const o = a + (b - a) * i / N; cx.lineTo(X(o), Y(te(o))); } cx.fillStyle = col; cx.fill(); }
  linea(xs.map((o, i) => [X(o), Y(s.z[i])]), '#7a5128', 1.6); linea(s.pol.map(p => [X(p[0]), Y(p[1])]), '#c8102e', 2.6); linea([[X(0), Y(z1) - 14], [X(0), Y(z0) + 14]], '#5b656b', 1, [8, 4, 2, 4]);
  rot(`PK ${s.rot}`, W_ / 2, hs - 22, '#2c3236', 'center', 17, 600); rot(`Desmonte ${n(s.D)} m², terraplén ${n(s.T)} m²`, W_ / 2, hs - 2, '#5b656b', 'center', 14);
  const M = C.S.map(q => q.m), lo = Math.min(0, ...M), hi = Math.max(0, ...M), y0 = hs + 44, y1 = H_ - 30, l = 64, Xm = p => l + (W_ - l - 20) * p / P.longitud, Ym = v => y1 - (y1 - y0) * (v - lo) / (hi - lo || 1);
  rot('Diagrama de masas (m³ acumulados)', l, hs + 24, '#2c3236', 'left', 14, 600); for (const v of new Set([lo, 0, hi])) { linea([[l, Ym(v)], [W_ - 20, Ym(v)]], v ? '#dfe4e0' : '#2c3236', 1); rot(n(v, 0), l - 6, Ym(v), '#5b656b', 'right', 12); }
  linea(C.S.map(q => [Xm(q.pk), Ym(q.m)]), '#00529b', 2.2); linea([[Xm(s.pk), y0 - 6], [Xm(s.pk), y1 + 4]], '#c8102e', 1.5); C.masa = { l, y: hs }; rot(pkT(0), l, H_ - 14, '#5b656b', 'left', 12); rot(pkT(P.longitud), W_ - 20, H_ - 14, '#5b656b', 'right', 12);
}

/* ---- ratón, dedo y teclado ---- */
const toques = new Map(); let pin = null;
const pos = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
function cerca(p) { const L = paso === 1 ? S.vertices.map(v => aP(v.x, v.y)) : paso === 2 && S.rasante && pf?.X ? S.rasante.map(r => [pf.X(r.pk), pf.Y(r.z)]) : []; let k = -1, d = 22; L.forEach((q, i) => { const w = Math.hypot(q[0] - p[0], q[1] - p[1]); if (w < d) { d = w; k = i; } }); return k; }
cv.addEventListener('pointerdown', e => {
  cv.setPointerCapture(e.pointerId); const p = pos(e); toques.set(e.pointerId, p);
  if (toques.size === 2) { arrastre = null; const [a, b] = [...toques.values()]; pin = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), e: vm.e }; return; }
  if (paso === 3 && C) { if (p[1] > C.masa.y) { arrastre = { t: 'masa' }; mueveMasa(p); } return; }
  if (modo && T) { pon(p); return; }
  const k = cerca(p); if (k >= 0) { sel = k; arrastre = { t: paso === 1 ? 'v' : 'r', k }; } else if (paso !== 2) arrastre = { t: 'm', p, x: vm.x, y: vm.y }; dibuja();
});
cv.addEventListener('pointermove', e => {
  const p = pos(e); if (toques.has(e.pointerId)) toques.set(e.pointerId, p);
  if (pin && toques.size === 2) { const [a, b] = [...toques.values()]; zoom([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], pin.e * Math.hypot(a[0] - b[0], a[1] - b[1]) / pin.d); return; }
  lectura(p); if (!arrastre) { cv.style.cursor = modo ? 'crosshair' : cerca(p) >= 0 ? 'grab' : 'default'; return; }
  if (arrastre.t === 'm') { vm.x = arrastre.x - (p[0] - arrastre.p[0]) / vm.e; vm.y = arrastre.y + (p[1] - arrastre.p[1]) / vm.e; }
  else if (arrastre.t === 'v') { const [x, y] = aM(...p), v = S.vertices[arrastre.k]; v.x = +x.toFixed(2); v.y = +y.toFixed(2); recalcula(); }
  else if (arrastre.t === 'r') { const r = S.rasante, k = arrastre.k, fin = !k || k === r.length - 1; if (fin && !S.libre) return; r[k].z = +invY(p[1]).toFixed(2); if (!fin) r[k].pk = +Math.max(r[k - 1].pk + 5, Math.min(r[k + 1].pk - 5, invX(p[0]))).toFixed(1); recalcula(); }
  else mueveMasa(p); dibuja();
});
const invX = x => (x - pf.l) / (W_ - pf.l - 20) * P.longitud, invY = y => pf.z0 + (H_ - pf.b - y) / (H_ - pf.b - 64) * (pf.z1 - pf.z0);
const suelta = e => { toques.delete(e.pointerId); if (toques.size < 2) pin = null; const a = arrastre; arrastre = null; if (a && 'vr'.includes(a.t)) { cambiado = true; if (!vivo) { pinta(); dibuja(); } cambiado = false; } };
cv.addEventListener('pointerup', suelta); cv.addEventListener('pointercancel', suelta); cv.addEventListener('pointerleave', () => { if (!arrastre) $('#lec').textContent = ''; });
cv.addEventListener('wheel', e => { if (paso === 2 || paso === 3 && C) return; e.preventDefault(); zoom(pos(e), vm.e * Math.exp(-e.deltaY * (e.ctrlKey ? .01 : .0015))); }, { passive: false });
function zoom(p, e) { const a = aM(...p); vm.e = Math.max(.01, Math.min(60, e)); const b = aM(...p); vm.x += a[0] - b[0]; vm.y += a[1] - b[1]; dibuja(); }
cv.addEventListener('keydown', e => {
  const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key], k = e.shiftKey ? 10 : 1; if (e.key === 'Escape') { modo = ''; herr(); return; } if (!d) return; e.preventDefault();
  if (paso === 1 && S.vertices[sel]) { S.vertices[sel].x += d[0] * k; S.vertices[sel].y += d[1] * k; recalcula(); } else if (paso === 2 && S.rasante?.[sel] && sel && sel < S.rasante.length - 1) { S.rasante[sel].pk += d[0] * k * 5; S.rasante[sel].z = +(S.rasante[sel].z + d[1] * k * .1).toFixed(2); recalcula(); } else if (paso === 3 && C) { C.i = Math.max(0, Math.min(C.S.length - 1, C.i + d[0])); pinta(); dibuja(); }
});
function mueveMasa(p) { const s = (p[0] - C.masa.l) / (W_ - C.masa.l - 20) * P.longitud; let k = 0; C.S.forEach((q, i) => { if (Math.abs(q.pk - s) < Math.abs(C.S[k].pk - s)) k = i; }); C.i = k; const r = $('#cual'); if (r) r.value = k; dibuja(); }
function lectura(p) {
  let t = ''; if (paso === 2 && pf?.X && P?.zt) { const s = invX(p[0]); if (s >= 0 && s <= P.longitud) { const i = P.f.findIndex(f => f >= s), h = A ? A.z[i] - P.zt[i] : 0; t = `PK ${pkT(Math.round(s))}  terreno ${n(P.zt[i])} m` + (A ? `  rasante ${n(A.z[i])} m  ${h < 0 ? 'desmonte' : 'terraplén'} ${n(Math.abs(h))} m` : ''); } }
  else if (T && !(paso === 3 && C)) { const [x, y] = aM(...p), z = cota(x, y); t = `X ${x.toFixed(1).replace('.', ',')}  Y ${y.toFixed(1).replace('.', ',')}` + (z == null ? '' : `  cota ${n(z, 1)} m`); } $('#lec').textContent = t;
}
function pon(p) {
  if (paso === 1) { // en el hueco donde menos alarga el recorrido, o a continuación del último
    const [x, y] = aM(...p), q = { x: +x.toFixed(2), y: +y.toFixed(2), R: 2 * RMIN[S.vp], A1: null, A2: null }, V = S.vertices, d = (a, b) => Math.hypot(a.x - b.x, a.y - b.y); let k = V.length, m = V.length ? d(V.at(-1), q) : 0;
    for (let i = 1; i < V.length; i++) { const c = d(V[i - 1], q) + d(q, V[i]) - d(V[i - 1], V[i]); if (c < m) { m = c; k = i; } } if (V.length > 1 && d(V[0], q) < m) k = 0;
    V.splice(k, 0, q); V.forEach((v, i) => { if (i && i < V.length - 1 && !v.R) v.R = 2 * RMIN[S.vp]; }); sel = k;
  } else if (S.rasante) { const s = invX(p[0]); if (s < 20 || s > P.longitud - 20) return; const r = { pk: +s.toFixed(1), z: +invY(p[1]).toFixed(2), Kv: null }; S.rasante.push(r); S.rasante.sort((a, b) => a.pk - b.pk); sel = S.rasante.indexOf(r); modo = ''; herr(); }
  cambiado = true; recalcula().then(() => cambiado = false);
}

/* ---- descargas ---- */
const nombre = () => (S.datos.titulo || 'trazado').replace(/[^\p{L}\d _-]/gu, '').trim() || 'trazado';
function baja(blob, n) { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = n; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 3e4); }
const CRC = Uint32Array.from({ length: 256 }, (_, i) => { for (let k = 0; k < 8; k++) i = i & 1 ? 0xEDB88320 ^ i >>> 1 : i >>> 1; return i >>> 0; });
function zip(L) { // ZIP sin comprimir
  const P = [], D = [], te = new TextEncoder(); let o = 0;
  for (const f of L) {
    const nm = te.encode(f.nombre); let c = ~0; for (const x of f.datos) c = CRC[(c ^ x) & 255] ^ c >>> 8; c = ~c >>> 0;
    const h = new DataView(new ArrayBuffer(26)); h.setUint16(0, 20, true); h.setUint16(2, 0x800, true); h.setUint16(8, 0x21, true); h.setUint32(10, c, true); h.setUint32(14, f.t, true); h.setUint32(18, f.t, true); h.setUint16(22, nm.length, true);
    P.push(Uint8Array.of(80, 75, 3, 4), h.buffer, nm, f.datos);
const e = new DataView(new ArrayBuffer(14)); e.setUint32(10, o, true); D.push(Uint8Array.of(80, 75, 1, 2, 20, 0), h.buffer, e.buffer, nm); o += 30 + nm.length + f.t;
  }
  const t = D.reduce((s, b) => s + b.byteLength, 0), f = new DataView(new ArrayBuffer(22)); f.setUint32(0, 0x06054b50, true); f.setUint16(8, L.length, true); f.setUint16(10, L.length, true); f.setUint32(12, t, true); f.setUint32(16, o, true);
  return new Blob([...P, ...D, f.buffer], { type: 'application/zip' });
}

/* ---- interfaz ---- */
function pasos() {
  const d = [true, !!T, !!P?.zt, !!A, !!C, !!C]; $('#pasos').innerHTML = PASOS.map((t, i) => `<button type="button" data-ir="${i}" ${i === paso ? 'aria-current="step"' : ''} ${d[i] ? '' : 'disabled'}>${i + 1} ${t}</button>`).join('');
}
function ve(i) { if (i === 4) { if (!C) return; irDrenaje(); } paso = i; modo = ''; sel = i === 2 ? 1 : 0; pf = null; pinta(); $('aside').scrollTop = 0; dibuja(); }
function herr() {
  const h = $('#herr'); h.innerHTML = paso === 1 ? `<button data-modo aria-pressed="${!!modo}">Añadir vértices</button><button data-enc>Encuadrar</button>` : paso === 2 && S.rasante ? `<button data-modo aria-pressed="${!!modo}">Añadir vértice</button>` : paso === 0 || paso === 5 ? '<button data-enc>Encuadrar</button>' : '';
}
const campo = (id, t, v, ex = '') => `<label ${ex}>${t}<input inputmode="decimal" data-c="${id}" value="${v == null ? '' : String(v).replace('.', ',')}"></label>`;
const texto = (id, t, v, ex = '') => `<label ${ex}>${t}<input data-t="${id}" value="${esc(v ?? '')}"></label>`;
function pinta() {
  const dr = paso === 4; $('#dren').hidden = !dr; $('#lienzo').hidden = $('aside').hidden = dr; pasos(); if (dr) return; herr(); const q = $('#panel'), foco = document.activeElement?.dataset, y = $('aside').scrollTop; q.innerHTML = [pTerreno, pPlanta, pAlzado, pTierras, null, pPlanos][paso]();
  if (ocupado) q.querySelectorAll('button').forEach(b => b.disabled = true);
  if (foco) for (const k of ['v', 'r', 'c', 't']) if (foco[k]) { q.querySelector(`[data-${k}="${CSS.escape(foco[k])}"]`)?.focus(); break; } $('aside').scrollTop = y; pintaNorma();
}
function pTerreno() {
  return `<h2>Terreno</h2><p>Abre un modelo digital (ASC o GeoTIFF en UTM) o cartografía con curvas de nivel en 3D (DXF o DGN V7). El archivo no sale de tu ordenador.</p>
  <div class="b"><button class="p" data-abrir>Abrir terreno</button><button data-ejemplo>Usar terreno de ejemplo</button></div><input type="file" id="fter" accept=".asc,.txt,.tif,.tiff,.dxf,.dgn,.dwg" hidden>
  ${errT ? `<p class="err">${esc(errT)}</p>` : ''}
  ${T ? `<h3>Terreno cargado</h3>${T.sintetico ? '<p class="avi">Terreno inventado para practicar. No corresponde a ningún lugar real.</p>' : `<p>${esc(T.nombre)}</p>`}<p>Cotas de ${n(T.zmin, 1)} a ${n(T.zmax, 1)} m, malla de ${n(T.malla, T.malla % 1 ? 1 : 0)} m. En el mapa, una curva cada ${n(T.eq, T.eq % 1 ? 1 : 0)} m.</p>${T.nota ? `<p>${esc(T.nota)}</p>` : ''}` : ''}
  ${capas ? `<h3>Capas del archivo</h3><p>Marca las que tienen curvas de nivel y, si las hay, las de puntos acotados.</p><div class="tab"><table><thead><tr><th>Capa<th class="r">Cotas (m)<th class="r">Vértices<th>Curvas<th>Puntos</tr></thead><tbody>${capas.map(c => `<tr><td>${esc(c.capa)}<td class="r">${n(c.z0, 0)} a ${n(c.z1, 0)}<td class="r">${n(c.nv, 0)}<td><input type="checkbox" data-cur="${esc(c.capa)}" ${c.curva ? 'checked' : ''} aria-label="Curvas en ${esc(c.capa)}"><td><input type="checkbox" data-pun="${esc(c.capa)}" ${c.punto ? 'checked' : ''} aria-label="Puntos en ${esc(c.capa)}"></tr>`).join('')}</tbody></table></div>
  <div class="g"><label>Tamaño de malla (m)<input id="malla" inputmode="decimal" value="${String(fich?.op?.malla ?? 2).replace('.', ',')}"></label><label>Sin terreno a más de (m)<input id="lejos" inputmode="decimal" value="${fich?.op?.lejos ?? 60}"></label></div><button class="p" data-malla>Crear terreno</button>` : ''}`;
}
function pPlanta() {
  const V = S.vertices;
  return `<h2>Planta</h2><div class="g"><label>Velocidad de proyecto<select id="vp">${Object.keys(RMIN).map(v => `<option ${+v === S.vp ? 'selected' : ''} value="${v}">C-${v} (${v} km/h)</option>`).join('')}</select></label><label>Radio mínimo<input value="${RMIN[S.vp]} m" disabled></label></div>
  ${errP ? `<p class="err">${esc(errP)}</p>` : ''}${P?.aviso ? `<p class="avi">${esc(P.aviso)}</p>` : ''}
  <p class="n">${V.length ? 'Arrastra los vértices en el mapa. Si dejas A en blanco, se usa la clotoide mínima de la norma; con 0, no hay clotoide.' : 'Pulsa «Añadir vértices» y marca el recorrido en el mapa.'}</p>
  ${V.length ? `<div class="tab"><table><thead><tr><th><th class="r">X (m)<th class="r">Y (m)<th class="r">R (m)<th class="r">A1<th class="r">A2<th></tr></thead><tbody>${V.map((v, i) => { const e = i && i < V.length - 1, c = (k, d, p = '') => `<td><input inputmode="decimal" data-v="${i}.${k}" value="${v[k] == null ? '' : String(+(+v[k]).toFixed(d)).replace('.', ',')}" placeholder="${p}" aria-label="${k} de V${i}" style="width:${k === 'x' ? 74 : k === 'y' ? 82 : 46}px">`; return `<tr><td>V${i}${c('x', 2)}${c('y', 2)}${e ? c('R', 1) + c('A1', 1, P ? n(P.A[i]?.[0] ?? 0, 0) : '') + c('A2', 1, P ? n(P.A[i]?.[1] ?? 0, 0) : '') : '<td><td><td>'}<td><button data-quita="${i}" aria-label="Quitar V${i}">×</button></tr>`; }).join('')}</tbody></table></div>` : ''}
  ${P ? `<p>Longitud ${n(P.longitud)} m</p>` : ''}<div class="b">${V.length ? '<button data-borrav>Borrar el eje</button>' : ''}${P?.zt ? '<button class="p" data-ir="2">Pasar al alzado</button>' : ''}</div>`;
}
function pAlzado() {
  const r = S.rasante;
  return `<h2>Alzado</h2>${errA ? `<p class="err">${esc(errA)}</p>` : ''}${!r ? '<p>Propón una rasante: el programa busca la que más se pega al terreno cumpliendo inclinaciones y acuerdos. Después puedes moverla.</p>' : '<p class="n">Arrastra los vértices en el perfil. Si dejas Kv en blanco, se usa el mínimo de la norma.</p>'}
  <div class="b"><button class="${r ? '' : 'p'}" data-prop>${r ? 'Proponer otra vez' : 'Proponer rasante'}</button></div>
  ${r ? `<div class="tab"><table><thead><tr><th class="r">PK (m)<th class="r">Cota (m)<th class="r">Kv (m)<th></tr></thead><tbody>${r.map((v, i) => { const e = i && i < r.length - 1, k = A?.ac.find(a => a.n === i), c = (q, d, p = '', x = '') => `<td><input inputmode="decimal" data-r="${i}.${q}" value="${v[q] == null ? '' : String(+(+v[q]).toFixed(d)).replace('.', ',')}" placeholder="${p}" ${x} aria-label="${q} del vértice ${i}">`; return `<tr>${c('pk', 2, '', e ? '' : 'disabled')}${c('z', 2, '', e || S.libre ? '' : 'disabled')}${e ? c('Kv', 0, k ? n(k.K, 0) : '') : '<td>'}<td>${e ? `<button data-quitar="${i}" aria-label="Quitar vértice ${i}">×</button>` : ''}</tr>`; }).join('')}</tbody></table></div>
  <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="libre" ${S.libre ? 'checked' : ''}>Fijar yo las cotas de los extremos</label>` : ''}${A ? '<div class="b"><button class="p" data-ir="3">Pasar a tierras</button></div>' : ''}`;
}
function pTierras() {
  const t = S.tipo; return `<h2>Sección y tierras</h2><div class="g">${campo('carril', 'Carril (m)', t.carril)}${campo('arcen', 'Arcén (m)', t.arcen)}${campo('berma', 'Berma (m)', t.berma)}${campo('cuneta', 'Ancho de cuneta (m)', t.cuneta)}${campo('firme', 'Espesor de firme (m)', t.firme)}${campo('tierra', 'Tierra vegetal (m)', t.tierra)}${campo('vehiculo', 'Vehículo para sobreancho (m)', t.vehiculo)}${campo('bombeo', 'Bombeo (%)', t.bombeo)}${campo('desmonte', 'Talud desmonte (H por 1V)', t.desmonte)}${campo('terraplen', 'Talud terraplén (H por 1V)', t.terraplen)}${campo('paso', 'Perfiles cada (m)', S.paso)}${campo('cp', 'Coeficiente de paso', S.cp)}</div><p class="n">Firme, cuneta y tierra vegetal son valores de partida: cámbialos por los de tu proyecto. El vehículo se mide del frente al eje trasero (10,1 m, autobús rígido); con 0 no hay sobreancho.</p>
  ${errC ? `<p class="err">${esc(errC)}</p>` : ''}<div class="b"><button class="${C ? '' : 'p'}" data-cub>Calcular tierras y visibilidad</button></div>
  ${C ? `<div class="vol"><span>Desmonte</span><b>${n(C.D, 0)} m³</b><span>Terraplén</span><b>${n(C.T, 0)} m³</b><span>${C.neto > 0 ? 'Sobran' : 'Faltan'}</span><b>${n(Math.abs(C.neto), 0)} m³</b>${C.V ? `<span>Tierra vegetal, aparte</span><b>${n(C.V, 0)} m³</b>` : ''}</div><label>Perfil dibujado<input type="range" id="cual" min="0" max="${C.S.length - 1}" value="${C.i}"></label><p class="n">También puedes arrastrar sobre el diagrama de masas.</p><button class="p" data-ir="4">Pasar a drenaje</button> <button data-ir="5">Ir a planos</button>` : ''}`;
}
function pPlanos() {
  const d = S.datos; return `<h2>Planos y anejos</h2><div class="g">${texto('titulo', 'Título del proyecto', d.titulo, 'class="l"')}${texto('autor', 'Autor', d.autor, 'class="l"')}${texto('centro', 'Centro', d.centro)}${texto('asignatura', 'Asignatura', d.asignatura)}${texto('fecha', 'Fecha', d.fecha)}${texto('sistema', 'Sistema de coordenadas', d.sistema)}${texto('cartografia', 'Cartografía', d.cartografia, 'class="l"')}${campo('equidistancia', 'Curvas de nivel cada (m)', d.equidistancia)}</div>
  ${errD ? `<p class="err">${esc(errD)}</p>` : ''}<div class="b"><button class="p" data-doc="planos">Crear planos</button><button data-doc="anejos">Crear anejos en Word</button><button data-doc="datos">Exportar datos y 3D</button></div>
  <p class="n">Los planos salen en A3, en PDF y DXF. Tardan alrededor de un minuto, y algo más la primera vez. En los anejos, lo marcado en amarillo te toca completarlo.</p>${pDren()}
  ${docs.length ? `<h3>Archivos creados</h3><ul class="arch">${docs.map((f, i) => `<li><a href="${f.url}" download="${esc(f.nombre)}">${esc(f.nombre)}</a> <span class="n">${n(f.t / 1024, 0)} kB</span></li>`).join('')}</ul><button data-zip>Descargar todo en un ZIP</button>` : ''}`;
}
let errD = '', avD = '';
const pDren = () => { const k = S.dren?.ents?.filter(e => ['cuenca', 'cuneta', 'odt', 'arq'].includes(e.k)).length; return `${avD ? `<p class="avi">${esc(avD)}</p>` : ''}<p class="n">${k ? `Con el drenaje dibujado (${k} objetos) se añaden la planta de drenaje y su anejo.` : 'Si dibujas el drenaje en su paso, se añaden la planta de drenaje y su anejo.'}</p>`; };
function pintaNorma() {
  const L = [...(P?.chk || []), ...(A?.chk || []), ...(C?.chk || [])], e = $('#norma'); if (!L.length) { e.innerHTML = '<h2>Norma 3.1-IC</h2><p class="n">Aquí verás qué cumple y qué no en cuanto haya un eje.</p>'; return; }
  const m = L.filter(q => q[0] === 'INCUMPLE'), a = L.filter(q => q[0] === 'AVISO' || q[0] === 'EXCEPCIONAL'), b = L.filter(q => q[0] === 'CUMPLE'), li = q => `<li class="${q[0]}"><b>${esc(q[1])}</b>: ${esc(q[2])}</li>`, pl = (k, s, p) => `${k} ${k === 1 ? s : p}`, ab = e.querySelector('details')?.open;
  e.innerHTML = `<h2>Norma 3.1-IC</h2><p class="rec ${m.length ? 'INCUMPLE' : ''}">${m.length ? pl(m.length, 'incumplimiento', 'incumplimientos') : 'Sin incumplimientos en lo comprobado'}${a.length ? `, ${pl(a.length, 'aviso', 'avisos')}` : ''}</p><ul>${[...m, ...a].map(li).join('')}</ul><details ${ab ? 'open' : ''}><summary>${pl(b.length, 'criterio que cumple', 'criterios que cumplen')}</summary><ul>${b.map(li).join('')}</ul></details><p class="n">No se comprueban las pérdidas de trazado en perspectiva, el nivel de servicio, los carriles adicionales ni los nudos. La V85 es una estimación.${C ? '' : ' Peraltes, desagüe y visibilidad se calculan en Tierras.'}</p>`;
}
document.addEventListener('click', async e => {
  const b = e.target.closest('button'); if (!b || b.disabled) return; const d = b.dataset;
  if (d.ir) ve(+d.ir); else if ('abrir' in d) $('#fter').click(); else if ('ejemplo' in d) { bd('readwrite', o => o.delete('fichero')); errT = ''; await ejemplo(true); } else if ('malla' in d) creaMalla();
  else if ('modo' in d) { modo = modo ? '' : 'pon'; herr(); } else if ('enc' in d) encuadra();
  else if (d.quita) { S.vertices.splice(+d.quita, 1); sel = 0; recalcula(); pinta(); dibuja(); } else if (d.quitar) { S.rasante.splice(+d.quitar, 1); recalcula(); }
  else if ('borrav' in d) { if (confirm(S.dren?.ents?.length ? '¿Borrar el eje, la rasante y el drenaje?' : '¿Borrar el eje y la rasante?')) { S.dren = null; S.vertices = []; S.rasante = null; await recalcula(); modo = 'pon'; pinta(); dibuja(); } }
  else if ('prop' in d) { try { errA = ''; const r = await conAviso('Buscando la rasante…', () => pide('proponer', {})); S.rasante = r; S.libre = false; sel = 1; pf = null; await recalcula(); } catch (x) { errA = x.message; } pinta(); }
  else if ('cub' in d) { try { errC = ''; const r = await conAviso('Calculando perfiles, volúmenes y visibilidad…', () => pide('secciones', { tipo: S.tipo, paso: Math.max(5, S.paso || 20), cp: S.cp, datos: S.datos })); C = r; C.i = C.S.reduce((k, s, i) => s.D + s.T > C.S[k].D + C.S[k].T ? i : k, 0); } catch (x) { C = null; errC = x.message; } pinta(); dibuja(); }
  else if (d.doc) { try { errD = avD = ''; const dren = d.doc === 'datos' ? null : await resumenDren(); const f = await conAviso('Preparando los documentos…', () => pide('documentos', { parte: d.doc, dren, datos: { ...S.datos, fecha: S.datos.fecha || new Date().toLocaleDateString('es-ES') } })); for (const q of f) { const o = docs.findIndex(x => x.nombre === q.nombre), r = { nombre: q.nombre, t: q.datos.length, datos: q.datos, url: URL.createObjectURL(new Blob([q.datos])) }; if (o >= 0) { URL.revokeObjectURL(docs[o].url); docs[o] = r; } else docs.push(r); } } catch (x) { errD = x.message; } pinta(); }
  else if ('zip' in d) baja(zip(docs), nombre() + '.zip'); else if (b.id === 'guardar') baja(new Blob([JSON.stringify({ programa: CLAVE, version: 1, ...S }, null, 1)], { type: 'application/json' }), nombre() + '.json');
  else if (b.id === 'abrir') $('#fproy').click();
});
document.addEventListener('change', async e => {
  const t = e.target, d = t.dataset;
  if (t.id === 'fter') { if (t.files[0]) abreTerreno(t.files[0]); t.value = ''; return; }
  if (t.id === 'fproy') { const f = t.files[0]; t.value = ''; if (!f) return; try { const j = JSON.parse(await f.text()); if (j.programa !== CLAVE) throw 0; S = mezcla(j); paso = 1; pinta(); encuadra(); await recalcula(); ve(1); } catch { alert('Ese archivo no es un proyecto de esta herramienta.'); } return; }
  if (t.id === 'vp') { S.vp = +t.value; [S.tipo.carril, S.tipo.arcen, S.tipo.berma] = SEC[S.vp]; }
  else if (t.id === 'libre') S.libre = t.checked;
  else if (t.id === 'cual') return;
  else if (d.t) { S.datos[d.t] = t.value.trim(); return guardaLocal(); }
  else if (d.v || d.r || d.c) {
    const v = leeN(t.value); if (Number.isNaN(v)) { t.setCustomValidity('Escribe un número'); t.reportValidity(); return; } t.setCustomValidity('');
    if (d.v) { const [i, k] = d.v.split('.'); if (v == null && 'xyR'.includes(k)) return pinta(); S.vertices[i][k] = v; }
    else if (d.r) { const [i, k] = d.r.split('.'); if (v == null && k !== 'Kv') return pinta(); S.rasante[i][k] = v; }
    else if (d.c === 'paso' || d.c === 'cp') { S[d.c] = v; C = null; docs = []; guardaLocal(); pinta(); return dibuja(); }
    else if (d.c === 'equidistancia') { S.datos.equidistancia = v > 0 ? v : 5; return guardaLocal(); }
    else S.tipo[d.c] = v ?? 0;
  } else return;
  cambiado = true; await recalcula(); cambiado = false;
});
document.addEventListener('input', e => { if (e.target.id === 'cual') { C.i = +e.target.value; dibuja(); } e.target.setCustomValidity?.(''); });
$('#lienzo').addEventListener('dragover', e => e.preventDefault()); $('#lienzo').addEventListener('drop', e => { e.preventDefault(); if (listo && e.dataTransfer.files[0]) { ve(0); abreTerreno(e.dataTransfer.files[0]); } });
addEventListener('error', e => console.error(e.message)); pinta(); avisa('Descargando el motor de cálculo…'); document.fonts?.ready.then(dibuja);
