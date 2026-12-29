#!/usr/bin/env python3
"""
trazado_alzado.py - Perfil del terreno y rasante sobre un eje de trazado_planta.py,
con comprobacion de la Norma 3.1-IC (carreteras convencionales C-40 a C-100).

TERRENO
  --mdt archivo.asc | .tif     modelo digital en UTM (el .tif necesita: pip install rasterio)
  --terreno-prueba SEMILLA     terreno SINTETICO aleatorio, solo para probar

RASANTE
  sin nada            propone la rasante que mas se pega al terreno cumpliendo la norma
  --rasante r.csv     pk,z,Kv de cada vertice (Kv vacio = minimo de la norma)

USO
  python trazado_alzado.py vertices.csv --vp 60 --mdt mdt.asc
  python trazado_alzado.py vertices.csv --vp 60 --mdt mdt.asc --rasante salida_alzado/rasante.csv

SALIDA: longitudinal.dxf, curvas_nivel.dxf, rasante.csv, perfil.csv, comprobacion_alzado.md, vista.png
"""
import argparse, csv, math, os, sys
import numpy as np
from trazado_planta import Eje, ErrorTrazado, fpk, leer, peralte, r_bombeo

# Vp: (inclinacion maxima %, excepcional %, Kv convexo, Kv concavo) por visibilidad de parada: tablas 5.2 y 5.3
ALZADO = {40: (7, 10, 250, 760), 50: (7, 10, 450, 1160), 60: (6, 8, 800, 1650), 70: (6, 8, 1400, 2300),
          80: (5, 7, 2300, 3000), 90: (5, 7, 3500, 3800), 100: (4, 5, 5200, 4800)}


FL = {40: .432, 50: .411, 60: .390, 70: .369, 80: .348, 90: .334, 100: .320, 110: .306, 120: .291}      # tabla 3.1


def parada(v, i=0.0):
    """Distancia de parada (m) a v km/h con inclinacion i en tanto por uno, + en subida (3.2.1)."""
    return v * 2 / 3.6 + v * v / (254 * (np.interp(v, list(FL), list(FL.values())) + i))


def kv_minimo(vp, i1, i2):
    """Kv minimo por visibilidad de parada. La tabla 5.3 vale en horizontal; si las dos rasantes tienen el mismo
    signo se corrige con la distancia de parada bajando la inclinacion media (5.3.2.1 y 5.3.3)."""
    _, _, kx, kc = ALZADO[vp]; con = i2 > i1; k = kc if con else kx
    if i1 * i2 <= 0:
        return float(k)
    f = (lambda D: D * D / (.5 + 2 * D * math.tan(math.radians(1)))) if con else (lambda D: D * D)
    return k * f(parada(vp, -abs(i1 + i2) / 2)) / f(parada(vp))


# ------------------------------------------------------------------ Terreno
class Terreno:
    """Malla regular; Z[fila, columna], x e y crecientes (centros de celda)."""
    def __init__(self, x, y, Z, nombre):
        self.x, self.y, self.Z, self.nombre = np.asarray(x, float), np.asarray(y, float), np.asarray(Z, float), nombre

    def z(self, X, Y):
        X, Y = np.asarray(X, float), np.asarray(Y, float)
        dx, dy = self.x[1] - self.x[0], self.y[1] - self.y[0]
        c, f = (X - self.x[0]) / dx, (Y - self.y[0]) / dy
        if (c < 0).any() or (f < 0).any() or (c > len(self.x) - 1).any() or (f > len(self.y) - 1).any():
            raise ErrorTrazado("el eje se sale del modelo del terreno; revise la zona y el huso UTM")
        j, i = np.minimum(c.astype(int), len(self.x) - 2), np.minimum(f.astype(int), len(self.y) - 2)
        u, v = c - j, f - i
        r = (self.Z[i, j] * (1-u) * (1-v) + self.Z[i, j+1] * u * (1-v)
             + self.Z[i+1, j] * (1-u) * v + self.Z[i+1, j+1] * u * v)
        if np.isnan(r).any():
            raise ErrorTrazado("hay huecos sin dato en el terreno bajo el eje")
        return r


def leer_mdt(ruta):
    nom = os.path.basename(ruta)
    if ruta.lower().endswith((".tif", ".tiff")):
        try:
            import rasterio
        except ImportError:
            raise ErrorTrazado("para leer GeoTIFF instale rasterio: pip install rasterio")
        with rasterio.open(ruta) as d:
            if d.crs and d.crs.is_geographic:
                raise ErrorTrazado("el MDT esta en grados; reproyectelo a UTM (EPSG:4083 en Canarias)")
            t = d.transform
            if t.b or t.d:
                raise ErrorTrazado("el MDT esta girado; remuestreelo en QGIS")
            Z = d.read(1, masked=True).astype(float).filled(np.nan)
            x = t.c + t.a * (np.arange(d.width) + .5)
            y = t.f + t.e * (np.arange(d.height) + .5)
        return Terreno(x, y[::-1], Z[::-1], nom) if t.e < 0 else Terreno(x, y, Z, nom)
    cab, n = {}, 0
    with open(ruta) as f:
        for l in f:
            p = l.split()
            if len(p) == 2 and p[0][0].isalpha():
                cab[p[0].lower()] = float(p[1]); n += 1
            else:
                break
    Z = np.loadtxt(ruta, skiprows=n, ndmin=2)
    if Z.shape != (int(cab["nrows"]), int(cab["ncols"])):
        raise ErrorTrazado("el .asc no tiene las filas y columnas que dice su cabecera")
    Z[Z == cab.get("nodata_value", -9999)] = np.nan
    h = cab["cellsize"]
    x0 = cab["xllcenter"] if "xllcenter" in cab else cab["xllcorner"] + h / 2
    y0 = cab["yllcenter"] if "yllcenter" in cab else cab["yllcorner"] + h / 2
    return Terreno(x0 + h * np.arange(Z.shape[1]), y0 + h * np.arange(Z.shape[0]), Z[::-1], nom)


def terreno_prueba(eje, semilla, malla=5.0, margen=250.0):
    """Ladera sintetica de medianias: caida general, barrancos y ruido suave. NO es terreno real."""
    g = np.random.default_rng(semilla)
    P = np.array([eje.en(s)[:2] for s in np.linspace(0, eje.longitud, 200)])
    a, b = np.floor((P.min(0) - margen) / malla) * malla, np.ceil((P.max(0) + margen) / malla) * malla
    x, y = np.arange(a[0], b[0] + malla / 2, malla), np.arange(a[1], b[1] + malla / 2, malla)
    X, Y = np.meshgrid(x, y)
    u, v = X - a[0], Y - a[1]
    Z = 420 - .032 * u - .012 * v
    for _ in range(3):                                    # barrancos hacia el nordeste
        c, prof, an = g.uniform(.1, .9) * (b[0] - a[0]), g.uniform(8, 18), g.uniform(45, 90)
        d = u - c - .45 * (v - v.mean()) - 40 * np.sin(v / g.uniform(130, 220) + g.uniform(0, 6))
        Z -= prof * np.exp(-(d / an) ** 2)
    for lam, amp in ((420, 5), (190, 2), (80, .6)):
        for _ in range(5):
            t, f = g.uniform(0, 2 * math.pi, 2)
            Z += amp / 2.2 * np.sin(2 * math.pi * (u * math.cos(t) + v * math.sin(t)) / lam + f)
    return Terreno(x, y, Z, f"SINTETICO, semilla {semilla} (no es terreno real)")


def guardar_asc(t, ruta):
    h = t.x[1] - t.x[0]
    np.savetxt(ruta, t.Z[::-1], fmt="%.3f", comments="", header=(
        f"ncols {len(t.x)}\nnrows {len(t.y)}\nxllcorner {t.x[0]-h/2:.3f}\nyllcorner {t.y[0]-h/2:.3f}\n"
        f"cellsize {h:g}\nNODATA_value -9999"))


# ------------------------------------------------------------------ Rasante
class Rasante:
    """vertices: lista de (pk, z, Kv | None). Acuerdos parabolicos."""
    def __init__(self, vertices, vp):
        self.vp = vp
        self.imax, self.iexc, kx, kc = ALZADO[vp]
        self.pk = np.array([v[0] for v in vertices], float)
        self.zv = np.array([v[1] for v in vertices], float)
        if len(vertices) < 2 or (np.diff(self.pk) <= 0).any():
            raise ErrorTrazado("la rasante necesita dos o mas vertices con PK creciente")
        self.i = np.diff(self.zv) / np.diff(self.pk)
        self.ac = []
        for n in range(1, len(vertices) - 1):
            th = self.i[n] - self.i[n - 1]                # + concavo, - convexo
            kmin = kv_minimo(vp, self.i[n - 1], self.i[n])
            K = vertices[n][2]
            if K is None:
                K = max(kmin, vp / abs(th)) if abs(th) > 1e-6 else 0
                K = math.ceil(K / 50 - 1e-9) * 50
            self.ac.append(dict(n=n, pk=self.pk[n], th=th, K=K, kmin=kmin, L=K * abs(th),
                                tipo="concavo" if th > 0 else "convexo"))
        ext = [(self.pk[0], self.pk[0])] + [(a["pk"] - a["L"]/2, a["pk"] + a["L"]/2) for a in self.ac] \
            + [(self.pk[-1], self.pk[-1])]
        for j, (a, b) in enumerate(zip(ext, ext[1:])):
            if a[1] > b[0] + 1e-6:
                raise ErrorTrazado(f"los acuerdos de los vertices {j} y {j+1} de la rasante se solapan "
                                   f"{a[1]-b[0]:.1f} m; separelos o reduzca Kv")

    def z(self, s):
        s = np.asarray(s, float)
        r = np.interp(s, self.pk, self.zv)
        for a in self.ac:
            if a["L"] > 0:
                d = a["L"] / 2 - np.abs(s - a["pk"])
                r = r + np.where(d > 0, np.sign(a["th"]) * d * d / (2 * a["K"]), 0)
        return r

    def comprobar(self, eje=None):
        o, vp = [], self.vp
        add = lambda e, w, t: o.append((e, w, t))
        si = lambda c: "CUMPLE" if c else "INCUMPLE"
        for j, i in enumerate(self.i):
            w, p = f"rasante PK {fpk(self.pk[j])} a {fpk(self.pk[j+1])}", abs(i) * 100
            e = "CUMPLE" if p <= self.imax + 1e-6 else "EXCEPCIONAL" if p <= self.iexc + 1e-6 else "INCUMPLE"
            add(e, w, f"inclinacion {i*100:+.2f} %, maxima {self.imax} % (excepcional {self.iexc} %)")
            e = "CUMPLE" if p >= .5 - 1e-6 else "EXCEPCIONAL" if p >= .2 - 1e-6 else "INCUMPLE"
            add(e, w, f"inclinacion {p:.2f} %, minima 0,5 % (excepcional 0,2 %)")
            d, m = self.pk[j+1] - self.pk[j], vp / 3.6 * 10
            add("CUMPLE" if d >= m - 1e-6 else "AVISO", w, f"{d:.0f} m entre vertices, minimo {m:.0f} m (10 s) salvo justificacion")
        for a in self.ac:
            w = f"acuerdo {a['tipo']} PK {fpk(a['pk'])}"
            if a["L"] == 0:
                add(si(abs(a["th"]) < 1e-6), w, "cambio de inclinacion sin acuerdo")
                continue
            add(si(a["K"] >= a["kmin"] - 1e-6), w, f"Kv {a['K']:.0f} m, minimo {a['kmin']:.0f} m por visibilidad de parada" + (" con esa pendiente" if a["kmin"] > ALZADO[vp][3 if a["th"] > 0 else 2] + .5 else ""))
            add(si(a["L"] >= vp - 1e-6), w, f"longitud {a['L']:.1f} m, minimo {vp} m")
            if a["K"] > 5000:
                add("AVISO", w, "Kv mayor de 5000 m: confirmar el drenaje")
            if eje is not None:                            # capitulo 6
                self._coordinar(eje, a, w, add)
        for j, i in enumerate(self.i):
            d = self.pk[j+1] - self.pk[j]
            if abs(i) * 100 >= self.imax - 1e-6 and d > 3000:
                add("AVISO", f"rasante PK {fpk(self.pk[j])}", f"{d:.0f} m con la inclinacion maxima; no debe pasar de 3000 m salvo justificacion")
        return o


    def _coordinar(self, eje, a, w, add):
        ini, fin = a["pk"] - a["L"] / 2, a["pk"] + a["L"] / 2
        for e in eje.elementos:
            if e.tipo != "circular" or 1 / abs(e.k0) >= r_bombeo(self.vp) or fin <= e.pk or ini >= e.pk + e.L:
                continue
            R = 1 / abs(e.k0); p = peralte(R, self.vp)
            def en_clotoide(s):
                return any(q.tipo == "clotoide" and q.vertice == e.vertice and q.pk <= s <= q.pk + q.L for q in eje.elementos)
            ok = en_clotoide(ini) and en_clotoide(fin)
            add("CUMPLE" if ok else "AVISO", w, f"coincide con la curva V{e.vertice}: sus tangencias (PK {fpk(ini)} y {fpk(fin)}) "
                f"{'estan' if ok else 'deberian estar'} dentro de las clotoides")
            if self.vp <= 60:
                add("CUMPLE" if a["K"] / R >= 6 or abs(a["K"] * p / (100 * R) - 1) < .02 else "AVISO", w,
                    f"Kv/R = {a['K']/R:.1f} con la curva V{e.vertice}; debe ser 6 o mas, o Kv = {100*R/p:.0f} m")


def proponer(s, zt, vp, z0=None, z1=None, eje=None):
    """Rasante que minimiza la cota roja media, con extremos fijos (por defecto en el terreno).
    Con eje, busca ademas que los acuerdos se coordinen con las curvas en planta (capitulo 6)."""
    from scipy.optimize import linprog
    from scipy.sparse import bmat, csr_matrix, identity
    imax, _, kx, kc = ALZADO[vp]
    imax = imax / 100
    LT = float(s[-1])
    z0, z1 = zt[0] if z0 is None else z0, zt[-1] if z1 is None else z1
    if abs(z1 - z0) / LT > imax:
        raise ErrorTrazado(f"entre extremos hay un {abs(z1-z0)/LT*100:.1f} % de media y el maximo es "
                           f"{imax*100:.0f} %; alargue el eje o cambie sus extremos")
    dmin, N = vp / 3.6 * 10, len(s)
    memo = {}; holgura = [1.0]

    def lp(pk, signos=None):
        cl = (tuple(pk), signos, holgura[0])
        if cl in memo:
            return memo[cl]
        p = np.array([0, *pk, LT], float); m = len(p); d = np.diff(p)
        G = np.zeros((m - 1, m)); G[range(m-1), range(m-1)] = -1 / d; G[range(m-1), range(1, m)] = 1 / d
        B = np.zeros((N, m)); j = np.clip(np.searchsorted(p, s, "right") - 1, 0, m - 2); t = (s - p[j]) / d[j]
        B[range(N), j] = 1 - t; B[range(N), j + 1] = t
        # variables: z(m), h(m) semilongitud de acuerdo, e(N) |cota roja|
        q = m - 2; T = np.zeros((q, m))
        for a in range(q):
            T[a] = (G[a + 1] - G[a]) / 2
        H = np.zeros((q, m)); H[range(q), range(1, m - 1)] = 1
        S = np.zeros((m - 1, m)); S[range(m-1), range(m-1)] = 1; S[range(m-1), range(1, m)] = 1
        I = identity(N); cs = csr_matrix
        filas = [[cs(B), None, -I], [cs(-B), None, -I], [None, cs(S), cs((m-1, N))]]
        rhs = [zt, -zt, d]
        if q:
            filas += [[cs(T * (kc * holgura[0] + 50)), cs(-H), None], [cs(-T * (kx * holgura[0] + 50)), cs(-H), None]]; rhs += [np.zeros(q)] * 2
        if signos:
            filas.append([cs(-np.diag(signos) @ G), cs((m-1, m)), None]); rhs.append(-np.full(m - 1, .005))
        filas.append([cs(G), cs((m-1, m)), None]); rhs.append(np.full(m - 1, imax))
        filas.append([cs(-G), cs((m-1, m)), None]); rhs.append(np.full(m - 1, imax))
        lim = [(z0, z0)] + [(None, None)] * q + [(z1, z1)] + [(0, 0)] + [((vp + 15) / 2, None)] * q + [(0, 0)] + [(0, None)] * N
        r = linprog(np.r_[np.zeros(2 * m), np.ones(N) / N], bmat(filas, format="csr"), np.concatenate(rhs), bounds=lim, method="highs")
        memo[cl] = (r.fun, r.x[:m]) if r.status == 0 else (math.inf, None)
        return memo[cl]

    PEN = .30                                             # m de cota roja media que debe ahorrar cada vertice
    pk, prop = [], [(lp([])[0], [])]
    for _ in range(max(0, int(LT / dmin) - 1)):
        sep = lambda q: all(b - a >= dmin for a, b in zip([0, *q], [*q, LT]))
        cand = [sorted(pk + [c]) for c in np.arange(math.ceil(dmin / 20) * 20, LT - dmin + 1, 40.)]
        cand = [c for c in cand if sep(c)]
        if not cand:
            break
        n = len(pk) + 1                                   # dos arranques: el mejor anterior y vertices equidistantes
        cand.append([round(LT * k / (n + 1), 3) for k in range(1, n + 1)])
        q = min(cand, key=lambda c: lp(c)[0]); f = lp(q)[0]
        mov = math.isfinite(f)
        while mov:
            mov = False
            for k in range(len(q)):
                for dd in (-60, -20, 20, 60):
                    r = q[:k] + [q[k] + dd] + q[k+1:]
                    if sep(r) and lp(r)[0] < f - 1e-6:
                        q, f, mov = r, lp(r)[0], True
        pk = q
        prop.append((f + PEN * len(q), q))
    tope = max(kv_minimo(vp, i, i + d) / k for i, d, k in ((-imax, 1e-6, kc), (-imax, -1e-6, kx)))
    circ = [(e.pk, e.pk + e.L, *(sum(q.L for q in eje.elementos if q.tipo == "clotoide" and q.vertice == e.vertice and (q.pk < e.pk) == ant) for ant in (True, False)))
            for e in eje.elementos if e.tipo == "circular" and 1 / abs(e.k0) < r_bombeo(vp)] if eje is not None else []

    def montar(pk):
        """Rasante con esos vertices, o None. Evita tramos casi horizontales y ajusta Kv a las curvas."""
        for holgura[0] in (1.0, tope):
            z = lp(pk)[1]
            if z is None:
                continue
            p = np.array([0, *pk, LT]); g = np.diff(z) / np.diff(p)
            if (abs(g) < .005 - 1e-9).any() and len(g) < 9:
                import itertools
                op = [(1, -1) if abs(a) < .005 else (int(np.sign(a)),) for a in g]
                r = min((lp(pk, sg) for sg in itertools.product(*op)), key=lambda r: r[0])
                z = r[1] if r[1] is not None else z
            try:
                R = Rasante([(a, b, None) for a, b in zip(p, z)], vp)
            except ErrorTrazado:
                continue
            for a in R.ac:                                # acuerdo que abarca la curva y acaba en sus clotoides
                for u, v, l1, l2 in circ:
                    if min(l1, l2) <= 0 or a["pk"] + a["L"] / 2 <= u or a["pk"] - a["L"] / 2 >= v:
                        continue
                    lo, hi = 2 * max(a["pk"] - u, v - a["pk"]), 2 * min(a["pk"] - u + l1, v - a["pk"] + l2)
                    if lo + 4 < hi and abs(a["th"]) > 1e-6:
                        K = math.ceil(max(a["K"], (lo + .25 * (hi - lo)) / abs(a["th"])) / 50) * 50
                        if K * abs(a["th"]) < hi:
                            V = [(x, y, k) for x, y, k in zip(R.pk, R.zv, [None] + [q["K"] for q in R.ac] + [None])]; V[a["n"]] = (*V[a["n"]][:2], K)
                            try:
                                R = Rasante(V, vp)
                            except ErrorTrazado:
                                pass
                    break
            return R
        return None

    hechas = {}

    def nota(pk):
        cl = tuple(round(p, 1) for p in pk)
        if cl not in hechas:
            R = montar(list(pk))
            if R is None:
                hechas[cl] = (math.inf, None)
            else:
                av = 0 if eje is None else sum(c[0] != "CUMPLE" and ("coincide" in c[2] or "Kv/R" in c[2]) for c in R.comprobar(eje))
                hechas[cl] = (float(np.abs(R.z(s) - zt).mean()) + PEN * len(pk) + .6 * av, R)
        return hechas[cl]

    ini = sorted((q for q in prop if math.isfinite(q[0])), key=lambda t: t[0])[:4]
    if not ini:
        raise ErrorTrazado("no hay rasante que cumpla la norma con esos extremos")
    mejor = min((list(q[1]) for q in ini), key=lambda p: nota(p)[0])
    if circ:
        sep = lambda q: all(b - a >= dmin for a, b in zip([0, *q], [*q, LT]))
        for q in sorted((list(q[1]) for q in ini), key=lambda p: nota(p)[0])[:2]:
            mov = True
            while mov and len(hechas) < 260:
                mov = False
                for k in range(len(q)):
                    for x in [q[k] + d for d in (-100, -40, -15, 15, 40, 100)] + [(u + v) / 2 for u, v, *_ in circ if abs((u + v) / 2 - q[k]) < 350]:
                        r = q[:k] + [round(float(x), 1)] + q[k+1:]
                        if sep(r) and nota(r)[0] < nota(q)[0] - 1e-6:
                            q, mov = r, True
            if nota(q)[0] < nota(mejor)[0]:
                mejor = q
    if nota(mejor)[1] is None:
        raise ErrorTrazado("no hay rasante que cumpla la norma con esos extremos")
    return nota(mejor)[1]


# ------------------------------------------------------------------ Salidas
def exportar(eje, ter, ras, carpeta, paso=20.0, ev=10.0):
    import ezdxf
    from ezdxf.enums import TextEntityAlignment as TA
    os.makedirs(carpeta, exist_ok=True)
    r = lambda n: os.path.join(carpeta, n)
    LT = eje.longitud
    pks = [*np.arange(0, LT - 1e-6, paso), LT]
    f = np.unique(np.r_[np.arange(0, LT, 5.), pks])
    xy = np.array([eje.en(a)[:2] for a in f]); zt = ter.z(xy[:, 0], xy[:, 1]); zr = ras.z(f)
    ix = {round(a, 6): n for n, a in enumerate(f)}; col = [ix[round(a, 6)] for a in pks]

    doc = ezdxf.new("R2010", setup=True); doc.units = ezdxf.units.M; ms = doc.modelspace()
    for n, c in (("TERRENO", 3), ("RASANTE", 1), ("VERTICES_RASANTE", 8), ("GUITARRA", 7), ("TEXTOS", 7), ("CURVATURA", 5)):
        doc.layers.add(n, color=c)
    base = math.floor(min(zt.min(), zr.min()) / 5) * 5 - 5
    Y = lambda z: (z - base) * ev
    txt = lambda t, p, h=2.5, rot=0, al=TA.MIDDLE_CENTER, capa="TEXTOS": ms.add_text(
        t, height=h, rotation=rot, dxfattribs={"layer": capa}).set_placement(p, align=al)
    ms.add_lwpolyline([(a, Y(b)) for a, b in zip(f, zt)], dxfattribs={"layer": "TERRENO"})
    fino = np.unique(np.r_[np.arange(0, LT, 1.), f])
    ms.add_lwpolyline([(a, Y(b)) for a, b in zip(fino, ras.z(fino))], dxfattribs={"layer": "RASANTE"})
    ms.add_lwpolyline([(a, Y(b)) for a, b in zip(ras.pk, ras.zv)], dxfattribs={"layer": "VERTICES_RASANTE", "linetype": "DASHED"})
    techo = Y(max(zt.max(), zr.max(), ras.zv.max()))
    for a in ras.ac:
        for q in (a["pk"] - a["L"]/2, a["pk"] + a["L"]/2):
            ms.add_line((q, Y(float(ras.z(q)))), (q, techo + 12), dxfattribs={"layer": "VERTICES_RASANTE"})
        txt(f"Kv={a['K']:.0f}  L={a['L']:.1f}", (a["pk"], techo + 20))
        txt(f"PK {fpk(a['pk'])}  Z={ras.zv[a['n']]:.2f}", (a["pk"], techo + 15))
    for n, i in enumerate(ras.i):
        c = (ras.pk[n] + ras.pk[n+1]) / 2
        txt(f"{i*100:+.2f} %  en {ras.pk[n+1]-ras.pk[n]:.0f} m", (c, Y(float(ras.z(c))) + 12), capa="RASANTE")
    for z in np.arange(base, max(zt.max(), zr.max()) + 5, 5):
        ms.add_line((-4, Y(z)), (0, Y(z)), dxfattribs={"layer": "GUITARRA"}); txt(f"{z:.0f}", (-5, Y(z)), al=TA.MIDDLE_RIGHT)
    ms.add_line((0, 0), (0, techo), dxfattribs={"layer": "GUITARRA"})
    alt, filas = 18, ["PK", "COTA TERRENO", "COTA RASANTE", "DESMONTE", "TERRAPLEN", "CURVATURA"]
    for n in range(len(filas) + 1):
        ms.add_line((-60, -n * alt), (LT, -n * alt), dxfattribs={"layer": "GUITARRA"})
    for n, t in enumerate(filas):
        txt(t, (-58, -(n + .5) * alt), 3, al=TA.MIDDLE_LEFT)
    for a, c in zip(pks, col):
        if LT - paso / 3 < a < LT:
            continue                                      # evita solapar rotulos en el ultimo PK
        ms.add_line((a, 0), (a, Y(max(zt[c], zr[c]))), dxfattribs={"layer": "GUITARRA", "color": 8})
        h = zr[c] - zt[c]
        for n, t in enumerate((fpk(a)[:-4] if a == round(a) else fpk(a)[:-1], f"{zt[c]:.2f}", f"{zr[c]:.2f}",
                               f"{-h:.2f}" if h < 0 else "", f"{h:.2f}" if h >= 0 else "")):
            if t:
                txt(t, (a, -(n + .5) * alt), 2.5, 90)
    y0 = -5.5 * alt; pts = []
    kmax = max([abs(e.k0) for e in eje.elementos] + [1e-9])
    for e in eje.elementos:                               # derecha arriba
        pts += [(e.pk, y0 - e.k0 / kmax * 7), (e.pk + e.L, y0 - e.k1 / kmax * 7)]
        if e.tipo == "circular":
            txt(f"R={abs(1/e.k0):.0f}", (e.pk + e.L / 2, y0))
    ms.add_lwpolyline(pts, dxfattribs={"layer": "CURVATURA"})
    txt(f"PERFIL LONGITUDINAL C-{eje.vp}  -  vertical exagerada x{ev:g}  -  terreno: {ter.nombre}", (0, techo + 32), 4, al=TA.MIDDLE_LEFT)
    doc.saveas(r("longitudinal.dxf"))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(13, 11), height_ratios=[1.5, 1], layout="constrained")
    niv = np.arange(math.floor(np.nanmin(ter.Z)), np.nanmax(ter.Z) + 1, 1.)
    cn = a1.contour(ter.x, ter.y, ter.Z, levels=niv, colors="#a98b6a", linewidths=[1 if n % 5 == 0 else .35 for n in niv])
    a1.clabel(cn, levels=[n for n in niv if n % 5 == 0], fontsize=7, fmt="%d")
    a1.plot(*xy.T, color="#c0261f", lw=2.5)
    for q in range(0, int(LT) + 1, 200):
        X, Yy = eje.en(q)[:2]; a1.plot(X, Yy, "o", color="#c0261f", ms=5); a1.annotate(fpk(q)[:-4], (X, Yy), xytext=(6, 6), textcoords="offset points", fontsize=9, weight="bold")
    a1.set_aspect("equal"); a1.ticklabel_format(useOffset=False, style="plain"); a1.set_title(f"Planta sobre el terreno. {ter.nombre}")
    a2.fill_between(f, zt, zr, where=zr < zt, color="#d9a066", alpha=.6, label="Desmonte", interpolate=True)
    a2.fill_between(f, zt, zr, where=zr >= zt, color="#8fb573", alpha=.6, label="Terraplén", interpolate=True)
    a2.plot(f, zt, color="#5b4630", label="Terreno"); a2.plot(f, zr, color="#c0261f", lw=2, label="Rasante")
    a2.set(xlabel="PK (m)", ylabel="Cota (m)", title="Perfil longitudinal", xlim=(0, LT)); a2.legend(ncols=4); a2.grid(alpha=.3)
    fig.savefig(r("vista.png"), dpi=110); plt.close(fig)

    d2 = ezdxf.new("R2010"); d2.units = ezdxf.units.M; m2 = d2.modelspace()
    d2.layers.add("CURVAS_NIVEL", color=8); d2.layers.add("CURVAS_MAESTRAS", color=34)
    for n, segs in zip(cn.levels, cn.allsegs):
        for sg in segs:
            if len(sg) > 1:
                m2.add_lwpolyline(sg, dxfattribs={"elevation": float(n), "layer": "CURVAS_MAESTRAS" if n % 5 == 0 else "CURVAS_NIVEL"})
    d2.saveas(r("curvas_nivel.dxf"))

    def tabla(n, cab, fi):
        with open(r(n), "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h); w.writerow(cab); w.writerows(fi)
    K = {a["n"]: a["K"] for a in ras.ac}
    tabla("rasante.csv", ["pk", "z", "Kv"], [[f"{a:.3f}", f"{b:.4f}", f"{K[n]:g}" if n in K else ""] for n, (a, b) in enumerate(zip(ras.pk, ras.zv))])
    tabla("perfil.csv", ["pk", "x", "y", "z_terreno", "z_rasante", "cota_roja (+ terraplen)"],
          [[fpk(a), *(f"{v:.3f}" for v in (*xy[c], zt[c], zr[c], zr[c] - zt[c]))] for a, c in zip(pks, col)])
    res = ras.comprobar(eje); h = zr - zt
    with open(r("comprobacion_alzado.md"), "w", encoding="utf-8") as g:
        g.write(f"# Comprobacion del alzado (3.1-IC)\n\nC-{eje.vp}. Terreno: {ter.nombre}.\n\n")
        g.write(f"Desmonte maximo en el eje {max(0, -h.min()):.2f} m, terraplen maximo {max(0, h.max()):.2f} m, "
                f"cota roja media {np.trapezoid(h, f)/LT:+.2f} m.\n\n| Estado | Elemento | Comprobacion |\n|---|---|---|\n")
        for a in res:
            g.write("| " + " | ".join(a) + " |\n")
        g.write("\n## Sin comprobar todavia\n\n- Perdidas de trazado y de orientacion (hace falta simulacion en perspectiva)\n- Visibilidad de adelantamiento\n"
                "- Carriles adicionales en rampa\n- Galibos y drenaje en los barrancos (el terraplen pide obra de drenaje o estructura)\n")
    return res, h


def main():
    p = argparse.ArgumentParser(description="Perfil del terreno y rasante con comprobacion de la 3.1-IC")
    p.add_argument("vertices"); p.add_argument("--vp", type=int, default=60); p.add_argument("--radio", type=float)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--mdt"); g.add_argument("--terreno-prueba", type=int, metavar="SEMILLA")
    p.add_argument("--rasante"); p.add_argument("--z-inicio", type=float); p.add_argument("--z-fin", type=float)
    p.add_argument("--paso", type=float, default=20); p.add_argument("--salida", default="salida_alzado")
    a = p.parse_args()
    try:
        eje = Eje(leer(a.vertices, a.radio), a.vp)
        ter = leer_mdt(a.mdt) if a.mdt else terreno_prueba(eje, a.terreno_prueba)
        if a.rasante:
            with open(a.rasante, newline="", encoding="utf-8-sig") as f:
                v = [(float(q["pk"]), float(q["z"]), float(q["Kv"]) if (q.get("Kv") or "").strip() else None) for q in csv.DictReader(f)]
            if abs(v[0][0]) > .01 or abs(v[-1][0] - eje.longitud) > .01:
                raise ErrorTrazado(f"la rasante debe ir del PK 0 al {eje.longitud:.3f}")
            ras = Rasante(v, a.vp)
        else:
            s = np.linspace(0, eje.longitud, max(40, int(eje.longitud / 10)))
            q = np.array([eje.en(t)[:2] for t in s])
            ras = proponer(s, ter.z(q[:, 0], q[:, 1]), a.vp, a.z_inicio, a.z_fin, eje)
        res, h = exportar(eje, ter, ras, a.salida, a.paso)
        if not a.mdt:
            guardar_asc(ter, os.path.join(a.salida, "terreno_prueba.asc"))
    except ErrorTrazado as e:
        sys.exit(f"No se puede trazar: {e}")
    print(f"Terreno: {ter.nombre}\nDesmonte max {max(0,-h.min()):.2f} m, terraplen max {max(0,h.max()):.2f} m, media {h.mean():+.2f} m")
    for x in res:
        print("  {:12}{}: {}".format(*x))


if __name__ == "__main__":
    main()
