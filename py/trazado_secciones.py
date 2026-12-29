#!/usr/bin/env python3
"""
trazado_secciones.py - Secciones transversales, cubicacion, diagrama de masas y visibilidad de parada.
Necesita en la misma carpeta trazado_planta.py y trazado_alzado.py.

USO
  python trazado_secciones.py vertices.csv rasante.csv --mdt mdt.asc --vp 60

SECCION (por defecto): carril 3,5 m, arcen 1,5 m, desmonte 1:1, terraplen 3:2 (H:V), bombeo 2 %.
  --berma: si no se indica, el minimo de la tabla 7.1 segun la velocidad. --cuneta y --firme valen 0 mientras no se indiquen.
  --vehiculo: distancia (m) del frente al eje trasero para el sobreancho; 10,10 = autobus rigido patron.
  --firme E   baja la explanada E metros bajo la rasante: la cubicacion se hace hasta la explanada.

SALIDA: secciones.dxf, explanacion_3d.dxf, cubicacion.csv, resumen_cubicacion.md, visibilidad.csv, vista_secciones.png
"""
import argparse, csv, math, os, sys
from dataclasses import dataclass, replace
import numpy as np
from trazado_planta import RECTA_LIMITADA, Eje, ErrorTrazado, fpk, gradiente, grupo, leer, peralte
from trazado_alzado import FL, Rasante, leer_mdt, parada


# tabla 7.1, carretera convencional: Vp -> (carril min, carril max, arcen min, arcen max, berma min)
TABLA_7_1 = {100: (3.5, 3.5, 2.5, 2.5, 1.0), 90: (3.5, 3.5, 1.5, 1.5, 1.0), 80: (3.5, 3.5, 1.5, 1.5, 1.0), 70: (3.5, 3.5, 1.0, 1.5, .75),
             60: (3.5, 3.5, 1.0, 1.5, .75), 50: (3.0, 3.5, .5, 1.0, .5), 40: (3.0, 3.5, .5, 1.0, .5)}


@dataclass
class Tipo:
    carril: float = 3.5
    arcen: float = 1.5
    berma: float = 0.0
    cuneta: float = 0.0        # ancho de la cuneta triangular; profundidad = ancho / 4
    firme: float = 0.0
    desmonte: float = 1.0      # H por cada 1 V
    terraplen: float = 1.5
    bombeo: float = 2.0        # %
    tierra: float = 0.0        # espesor de tierra vegetal que se retira
    vehiculo: float = 0.0      # del frente al eje trasero, para el sobreancho; 10,10 = autobus rigido; 0 = sin sobreancho
    ancho: float = 80.0        # semiancho maximo de busqueda


def ley_peraltes(eje, b=2.0):
    """Ley de pendientes transversales por puntos (4.7.2 y figuras 4.6 a 4.10): (pk, izquierda, derecha), en %,
    + si sube hacia fuera. Entre puntos la variacion es lineal."""
    memo = eje.__dict__.setdefault("_ley", {}); cl = (round(b, 4), eje.carril)
    if cl in memo:
        return memo[cl]
    m = eje.carril / gradiente(eje.vp)            # metros de transicion por cada 1 % de variacion
    Ld = max(b * m, 20.0 if grupo(eje.vp) == 2 else 15.0) # vale para rasantes de mas y de menos del 1 %
    C = []
    for c in eje.curvas:
        p = peralte(c["R"], eje.vp)
        if not p:
            continue                                      # radio grande: bombeo, como en recta
        E = [e for e in eje.elementos if e.vertice == c["i"]]; te, ts = E[0].pk, E[-1].pk + E[-1].L
        t0, t1 = te + c["L1"], ts - c["L2"]
        if t1 - t0 < 30:                                  # 30 m con el peralte completo
            t0, t1 = (t0 + t1) / 2 - 15, (t0 + t1) / 2 + 15
        C.append(dict(sg=c["sg"], p=max(p, b), te=min(te, t0), ts=max(ts, t1), t0=t0, t1=t1, c0=c["L1"] > 0 and t0 > te, c1=c["L2"] > 0 and ts > t1))
    P = []
    lado = lambda c, ext, inte: (inte, ext) if c["sg"] > 0 else (ext, inte)

    def rama(c, ent):
        """De bombeo a peralte: [(distancia al inicio del peralte completo, exterior, interior)], creciente."""
        p = c["p"]; D = c["t0"] - c["te"] if ent else c["ts"] - c["t1"]
        if c["c0"] if ent else c["c1"]:
            l = min(Ld, max(D * b / p, D - (p - b) * m)); d = [(D + Ld, -b), (D, 0.), (D - l, b)]
        else:
            x = (p - b) * m; d = [(x + 2 * Ld, -b), (x + Ld, 0.), (x, b)]
        return [(u, v, -b) for u, v in d if u > 1e-9] + [(0., p, -p)]

    for n, c in enumerate(C):
        if n == 0:
            P += [(c["t0"] - d, *lado(c, e, i)) for d, e, i in rama(c, True)]
        if n + 1 == len(C):
            P += [(c["t1"] + d, *lado(c, e, i)) for d, e, i in rama(c, False)[::-1]]
            break
        q = C[n + 1]; A, B = rama(c, False), rama(q, True); hueco = q["te"] - c["ts"]
        if hueco > RECTA_LIMITADA[eje.vp] and c["t1"] + A[0][0] <= q["t0"] - B[0][0]:
            P += [(c["t1"] + d, *lado(c, e, i)) for d, e, i in A[::-1]] + [(q["t0"] - d, *lado(q, e, i)) for d, e, i in B]
        elif c["sg"] == q["sg"]:                          # figuras 4.7 y 4.9: no se recupera el bombeo
            x1, x2 = max(c["ts"], c["t1"] + (c["p"] - b) * m), min(q["te"], q["t0"] - (q["p"] - b) * m)
            P += [(c["t1"], *lado(c, c["p"], -c["p"]))]
            if x1 <= x2:
                P += [(x1, *lado(c, b, -b)), (x2, *lado(q, b, -b))]
            P += [(q["t0"], *lado(q, q["p"], -q["p"]))]
        else:                                             # figuras 4.8 y 4.10: la calzada gira entera
            mid = (c["ts"] + q["te"]) / 2; d1, d2 = mid - c["t1"], q["t0"] - mid
            l1, l2 = (min(Ld, max(d * b / k["p"], d - (k["p"] - b) * m)) for d, k in ((d1, c), (d2, q)))
            P += [(c["t1"], *lado(c, c["p"], -c["p"])), (mid - l1, *lado(c, b, -b)), (mid, 0., 0.), (mid + l2, *lado(q, b, -b)), (q["t0"], *lado(q, q["p"], -q["p"]))]
    if not P:
        P = [(0., -b, -b)]
    A = np.array(P, float); A = A[np.r_[True, np.diff(A[:, 0]) > 1e-9]]
    memo[cl] = A
    return A


def pendientes(eje, pk, bombeo=2.0):
    """Pendiente transversal (%) de cada lado, + si sube hacia fuera: (izquierda, derecha)."""
    A = ley_peraltes(eje, bombeo)
    return float(np.interp(pk, A[:, 0], A[:, 1])), float(np.interp(pk, A[:, 0], A[:, 2]))


def sobreancho(eje, pk, l):
    """Aumento de ancho de cada carril (m) en curvas de radio menor de 250 m (7.3.5); l = del frente al eje trasero."""
    o = 0.0
    for c in eje.curvas if l > 0 else ():
        if c["R"] >= 250:
            continue
        E = [e for e in eje.elementos if e.vertice == c["i"]]; a, z = E[0].pk + c["L1"], E[-1].pk + E[-1].L - c["L2"]
        w = max(0.0, 3.5 + l * l / (2 * c["R"]) - eje.carril)
        o = max(o, w * float(np.interp(pk, [a - max(30, c["L1"]), a, z, z + max(30, c["L2"])], [0, 1, 1, 0])))
    return o


def seccion(eje, ras, ter, t, pk, paso=0.25):
    """Explanada, taludes y areas en un PK. Desplazamientos + a la derecha."""
    x0, y0, th, k = eje.en(pk)
    n = int(round(t.ancho / paso))
    of = np.arange(-n, n + 1) * paso
    zt = ter.z(x0 + of * math.sin(th), y0 - of * math.cos(th))
    zr = float(ras.z(pk)); ze = zr - t.firme
    iz, de = pendientes(eje, pk, t.bombeo); B = t.carril + sobreancho(eje, pk, t.vehiculo) + t.arcen
    lados = []
    for sg, p in ((-1, iz), (1, de)):
        b = B
        pts = [(b, ze + p / 100 * b)]
        if t.berma:
            pts.append((b + t.berma, pts[0][1] + min(-.04, p / 100) * t.berma))   # 7.3.4
        g = lambda d: float(np.interp(sg * d, of, zt))
        d, z = pts[-1]
        corte = g(d) > z
        if corte and t.cuneta:
            c = [(d + t.cuneta / 2, z - t.cuneta / 4), (d + t.cuneta, z)]
            if g(c[-1][0]) > z:
                pts += c; d, z = pts[-1]
        m = 1 / t.desmonte if corte else -1 / t.terraplen
        nodos = [d] + [a for a in np.arange(math.floor(d / paso) + 1, n + 1) * paso if a > d + 1e-9]
        f = [z + m * (a - d) - g(a) for a in nodos]
        for a, b2, fa, fb in zip(nodos, nodos[1:], f, f[1:]):
            if fa == 0 or fa * fb <= 0:
                r = a if fa == fb else a + (b2 - a) * fa / (fa - fb)
                break
        else:
            raise ErrorTrazado(f"PK {fpk(pk)}: el talud {'de desmonte' if corte else 'de terraplen'} "
                               f"{'izquierdo' if sg < 0 else 'derecho'} no corta el terreno en {t.ancho:g} m; "
                               "hace falta muro, estructura o mover el eje o la rasante")
        pts.append((r, g(r)))
        lados.append([(sg * a, b2) for a, b2 in pts])
    pol = lados[0][::-1] + [(0.0, ze)] + lados[1]
    ox, oz = np.array(pol).T
    a = np.unique(np.r_[ox, of[(of > ox[0]) & (of < ox[-1])]])
    d = np.interp(a, ox, oz) - np.interp(a, of, zt)       # + terraplen
    A = {"D": 0., "T": 0., "Dc": 0., "Tc": 0.}; e = t.tierra
    for a1, a2, d1, d2 in zip(a, a[1:], d, d[1:]):
        q = sorted({0., 1., *((v - d1) / (d2 - d1) for v in (0., -e) if (d1 - v) * (d2 - v) < 0)})
        for f0, f1 in zip(q, q[1:]):
            u, v, p, r = a1 + (a2 - a1) * f0, a1 + (a2 - a1) * f1, d1 + (d2 - d1) * f0, d1 + (d2 - d1) * f1
            if (p + r) / 2 > 0:                           # se repone la tierra vegetal retirada bajo el terraplen
                p, r, c = p + e, r + e, "T"
            elif (p + r) / 2 < -e:                        # la capa superior del desmonte ya se ha retirado
                p, r, c = p + e, r + e, "D"
            else:
                continue
            g_ = (v - u) * (p + r) / 2; A[c] += abs(g_)
            w = u + (v - u) * ((p + 2 * r) / (3 * (p + r)) if p + r else .5)
            A[c + "c"] += abs(g_) * (1 + k * w)           # Pappus-Guldin
    A["V"] = (ox[-1] - ox[0]) * e
    return dict(pk=pk, pol=pol, of=of, zt=zt, zr=zr, x=x0, y=y0, th=th, k=k, iz=iz, de=de, b=B, **A)


def cubicar(eje, ras, ter, t, paso=20.0):
    pks = sorted({round(float(p), 6) for p in [*np.arange(0, eje.longitud, paso), *(e.pk for e in eje.elementos), eje.longitud]})
    S = []
    for p in pks:
        if S and p - S[-1]["pk"] < .05:
            continue
        S.append(seccion(eje, ras, ter, t, min(p, eje.longitud), ))
    vd = vt = vdc = vtc = vv = 0.
    for i, s in enumerate(S):
        if i:
            a = S[i - 1]; L = s["pk"] - a["pk"]
            s["vd"], s["vt"] = L * (a["D"] + s["D"]) / 2, L * (a["T"] + s["T"]) / 2
            vv += L * (a["V"] + s["V"]) / 2
            vdc += L * (a["Dc"] + s["Dc"]) / 2; vtc += L * (a["Tc"] + s["Tc"]) / 2
        else:
            s["vd"] = s["vt"] = 0.
        vd += s["vd"]; vt += s["vt"]
        s["ad"], s["at"] = vd, vt
    return S, dict(D=vd, T=vt, Dc=vdc, Tc=vtc, V=vv)


class Vista:
    """Superficie de plataforma, taludes y terreno para trazar visuales entre dos puntos de la calzada."""
    def __init__(self, eje, ras, ter, t):
        self.eje, self.ras, self.t = eje, ras, t; L = self.L = eje.longitud; t0 = replace(t, firme=0.0, tierra=0.0)
        self.ps = np.unique(np.r_[np.arange(0, L, 5.0), L]); G = []
        for p in self.ps:
            s = seccion(eje, ras, ter, t0, p); ox, oz = np.array(s["pol"]).T
            G.append(np.where((s["of"] >= ox[0]) & (s["of"] <= ox[-1]), np.interp(s["of"], ox, oz), s["zt"]))
        self.G = np.array(G); self.of = s["of"]
        self.q = np.unique(np.r_[np.arange(0, L, 1.0), L]); self.ax = np.array([eje.en(a) for a in self.q])

    def sup(self, p, o):
        ps, of, G = self.ps, self.of, self.G
        i = np.clip(np.searchsorted(ps, p, "right") - 1, 0, len(ps) - 2); u = (p - ps[i]) / (ps[i+1] - ps[i])
        c = np.clip((o - of[0]) / (of[1] - of[0]), 0, len(of) - 1.001); j = c.astype(int); v = c - j
        return (G[i, j]*(1-v) + G[i, j+1]*v) * (1-u) + (G[i+1, j]*(1-v) + G[i+1, j+1]*v) * u

    def xy(self, p, o):
        x, y, th, _ = self.eje.en(p)
        return np.array([x + o * math.sin(th), y - o * math.cos(th)])

    def libre(self, p0, p1, o0, o1, h=.50):
        """Hay visual entre el ojo a 1,10 m en (p0, o0) y un punto a altura h en (p1, o1)."""
        a, b = self.xy(p0, o0), self.xy(p1, o1); za = float(self.sup(np.array([p0]), np.array([o0]))[0]) + 1.10
        zb = float(self.sup(np.array([p1]), np.array([o1]))[0]) + h
        D = np.hypot(*(b - a)); f = np.linspace(0, 1, max(3, int(D)))[1:-1]; P = a + (b - a) * f[:, None]
        lo, hi = sorted((p0, p1)); i0, i1 = max(0, int(lo) - 5), int(hi) + 6; w, qw = self.ax[i0:i1], self.q[i0:i1]
        n = ((P[:, None, 0] - w[None, :, 0])**2 + (P[:, None, 1] - w[None, :, 1])**2).argmin(1)
        dx, dy, c, s = P[:, 0] - w[n, 0], P[:, 1] - w[n, 1], np.cos(w[n, 2]), np.sin(w[n, 2])
        return bool((self.sup(np.clip(qw[n] + dx*c + dy*s, 0, self.L), dx*s - dy*c) < za + (zb - za) * f).all())


def visibilidad(eje, ras, ter, t, paso=10.0, vista=None):
    """Visibilidad de parada (3.2) en cada carril, simulando visuales sobre plataforma, taludes y terreno.
    Devuelve [(pk, sentido, parada a Vp, visibilidad, parada a V85)]. La visibilidad se mide hasta la mayor de las dos
    distancias; es None si falta eje para comprobar Vp, y la ultima columna es None si no se evalua V85."""
    W = vista or Vista(eje, ras, ter, t); L, q, ax = W.L, W.q, W.ax; R = []; s85, *v85 = eje.v85(); usar = eje.vp < 100 and bool(eje.curvas)
    for sg in (1, -1):                                    # 1: PK creciente, por la derecha del eje
        larga = np.r_[0, np.cumsum(np.diff(q) * (1 + (ax[1:, 3] + ax[:-1, 3]) / 2 * sg * t.carril / 2))]
        for p in np.arange(0, L + 1e-6, paso):
            i = float(ras.z(min(p + 1, L)) - ras.z(max(p - 1, 0))) / (min(p + 1, L) - max(p - 1, 0)) * sg
            Dp = eje.vp * 2 / 3.6 + eje.vp ** 2 / (254 * (FL[eje.vp] + i))
            D85 = parada(float(np.interp(p, s85, v85[0 if sg > 0 else 1])), i) if usar else None
            tope = max(Dp, D85 or 0); s0 = np.interp(p, q, larga); disp = tope
            for d in sorted({*np.arange(10, Dp, 5), Dp, *np.arange(Dp + 10, tope, 10), tope}):
                sf = s0 + sg * d
                if not 0 <= sf <= larga[-1]:
                    disp, D85 = (None, None) if d <= Dp else (Dp, None)       # falta trazado para comprobarlo
                    break
                pf = float(np.interp(sf, larga, q))
                if not all(W.libre(p, pf, 1.5 * sg, o * sg) for o in (0.0, t.carril / 2, t.carril)):
                    disp = max(d - 5, 0) if d <= Dp else max(d - 10, Dp); break
            R.append((float(p), sg, Dp, disp, D85))
    return R


# tablas 3.2 y 3.3: visibilidad para empezar y para acabar la prohibicion de adelantar
ADELANTAR = {40: (50, 150), 50: (75, 180), 60: (100, 220), 70: (130, 260), 80: (165, 300), 90: (205, 340), 100: (250, 400)}


def adelantamiento(eje, vista, paso=10.0):
    """Tramos con linea discontinua por sentido (3.2.3 y 3.2.4): {sentido: ([(pk inicial, pk final)], fraccion)}.
    Se mide sobre el eje; cerca del final solo cuenta la longitud que queda."""
    L = eje.longitud; d32, d33 = ADELANTAR[eje.vp]; o = {}
    for sg in (1, -1):
        P = np.arange(0, L + 1e-6, paso); P = P if sg > 0 else L - P; ok = False; T = []
        for p in P:
            v = 0.0
            for d in np.arange(paso, d33 + .1, paso):
                pf = p + sg * d
                if not 0 <= pf <= L or not vista.libre(p, pf, 1.5 * sg, -1.5 * sg, 1.10):
                    break
                v = d
            nuevo = v >= d33 - 1e-6 if not ok else v >= d32 - 1e-6
            if nuevo and not ok:
                T.append([p, p])
            if nuevo:
                T[-1][1] = p
            ok = nuevo
        T = [tuple(sorted(t)) for t in T if abs(t[1] - t[0]) >= d33 - 1e-6]
        o[sg] = (sorted(T), sum(b - a for a, b in T) / L)
    return o


def tramos_sin_visibilidad(V, paso=10.0):
    T = []
    for sg in (1, -1):
        m = [v for v in V if v[1] == sg and v[3] is not None and v[3] < v[2] - 1e-6]
        for v in m:
            if T and T[-1][2] == sg and v[0] - T[-1][1] <= paso + 1e-6:
                T[-1][1] = v[0]; T[-1][3] = min(T[-1][3], v[3]); T[-1][4] = max(T[-1][4], v[2])
            else:
                T.append([v[0], v[0], sg, v[3], v[2]])
    return T


def tramos_vis85(V, paso=10.0):
    """Tramos con visibilidad para Vp pero no para la V85 estimada."""
    return tramos_sin_visibilidad([(p, g, d85, v) for p, g, dp, v, d85 in V if v is not None and d85 is not None and v >= dp - 1e-6 and d85 > dp], paso)


def sin_eje(V):
    """Longitud final (m) sin comprobar en cada sentido, por falta de eje."""
    P = [v[0] for v in V]; paso = P[1] - P[0]
    return {g: paso * sum(1 for v in V if v[1] == g and v[3] is None) for g in (1, -1)}


def comprobar_seccion(eje, t, l=None, ras=None):
    c0, c1, a0, a1, b0 = TABLA_7_1[eje.vp]; o = []; g = gradiente(eje.vp)
    e = lambda ok, x, mal="INCUMPLE": o.append(("CUMPLE" if ok else mal, x))
    e(c0 <= t.carril <= c1, f"carril {t.carril:g} m; tabla 7.1: {c0:g}" + (f" a {c1:g}" if c1 > c0 else ""))
    e(t.arcen >= a0, f"arcen {t.arcen:g} m; tabla 7.1: {a0:g}" + (f" o {a1:g}" if a1 > a0 else ""))
    e(t.berma >= b0, f"berma {t.berma:g} m; minimo {b0:g}")
    e(t.bombeo >= 2, f"bombeo {t.bombeo:g} %; minimo 2 %")
    for c in eje.curvas:
        if c["R"] < 250:
            w = max(0.0, 3.5 + (t.vehiculo or 10.10) ** 2 / (2 * c["R"]) - t.carril)
            e(t.vehiculo > 0, f"curva V{c['i']} (R = {c['R']:.0f} m): sobreancho de {w:.2f} m por carril (7.3.5), {'incluido' if t.vehiculo > 0 else 'sin incluir en la cubicacion'}", "AVISO")
    A = ley_peraltes(eje, t.bombeo); d = np.diff(A, axis=0)
    if len(d):
        q = np.abs(d[:, 1:]).max(1) / d[:, 0] * eje.carril; n = int(q.argmax())
        e(q[n] <= g * 1.02, f"transicion del peralte: gradiente maximo {q[n]:.2f} % en PK {fpk(max(0, A[n, 0]))}, limite {g:.2f} % (4.4.3.2)")
    if ras is not None:
        s = np.unique(np.r_[np.arange(0, eje.longitud, 1.), eje.longitud]); i = np.gradient(ras.z(s), s) * 100
        P = np.hypot(np.array([np.interp(s, A[:, 0], A[:, j]) for j in (1, 2)]), i); mi, mx = P.min(0), P.max(0); n, m = int(mi.argmin()), int(mx.argmax())
        e(mi[n] >= .5 - 1e-6, f"desague: linea de maxima pendiente de {mi[n]:.2f} % en PK {fpk(s[n])}, minimo 0,5 % en toda la plataforma (5.2.1)" + ("" if mi[n] >= .5 - 1e-6 else f"; {int((mi < .5).sum())} m afectados"))
        e(mx[m] <= 10, f"maxima pendiente de la plataforma {mx[m]:.1f} % en PK {fpk(s[m])}; donde pueda haber hielo, 10 % como maximo", "AVISO")
    for v, x in ((t.firme, "espesor de firme"), (t.tierra, "tierra vegetal")):
        if not v:
            o.append(("AVISO", f"{x} sin definir: la cubicacion no lo tiene en cuenta"))
    return o


def mundo(s, o):
    return s["x"] + o * math.sin(s["th"]), s["y"] - o * math.cos(s["th"])


def exportar(eje, ras, ter, t, S, V, carpeta, cp=1.0, vis=(), sec=()):
    import ezdxf
    from ezdxf.enums import TextEntityAlignment as TA
    os.makedirs(carpeta, exist_ok=True)
    r = lambda n: os.path.join(carpeta, n)
    # --- transversales en columnas
    d = ezdxf.new("R2010", setup=True); d.units = ezdxf.units.M; m = d.modelspace()
    for n, c in (("TERRENO", 3), ("EXPLANACION", 1), ("EJE", 8), ("TEXTOS", 7)):
        d.layers.add(n, color=c)
    def lim(s):
        a, b = s["pol"][0][0] - 6, s["pol"][-1][0] + 6
        q = (s["of"] >= a) & (s["of"] <= b)
        zz = np.r_[s["zt"][q], [p[1] for p in s["pol"]]]
        return a, b, q, zz.min(), zz.max()
    L = [lim(s) for s in S]
    aw = max(max(-l[0], l[1]) for l in L) * 2 + 10; col, y = 0, 0.
    for i, (s, (a, b, q, z0, z1)) in enumerate(zip(S, L)):
        if i and i % 10 == 0:
            col, y = col + 1, 0.
        y -= z1 - z0 + 14
        X, Y = col * aw, lambda z: y + (z - z0)
        m.add_lwpolyline([(X + o, Y(z)) for o, z in zip(s["of"][q], s["zt"][q])], dxfattribs={"layer": "TERRENO"})
        m.add_lwpolyline([(X + o, Y(z)) for o, z in s["pol"]], dxfattribs={"layer": "EXPLANACION"})
        m.add_line((X, y - 1), (X, Y(z1) + 1), dxfattribs={"layer": "EJE"})
        for j, tx in enumerate((f"PK {fpk(s['pk'])}   Rasante {s['zr']:.2f}   Terreno {float(np.interp(0, s['of'], s['zt'])):.2f}",
                                f"Desmonte {s['D']:.2f} m2   Terraplen {s['T']:.2f} m2   Pend. {s['iz']:+.1f}/{s['de']:+.1f} %")):
            m.add_text(tx, height=.9, dxfattribs={"layer": "TEXTOS"}).set_placement((X, y - 3 - 1.5 * j), align=TA.MIDDLE_CENTER)
    d.saveas(r("secciones.dxf"))
    # --- explanacion en planta y 3D
    d = ezdxf.new("R2010", setup=True); d.units = ezdxf.units.M; m = d.modelspace()
    for n, c in (("EJE_3D", 7), ("BORDE_PLATAFORMA", 1), ("CABEZA_DESMONTE", 30), ("PIE_TERRAPLEN", 3),
                 ("SUP_PLATAFORMA", 8), ("SUP_TALUD_DESMONTE", 32), ("SUP_TALUD_TERRAPLEN", 82)):
        d.layers.add(n, color=c)
    P = lambda s, o, z: (*mundo(s, o), z)
    m.add_polyline3d([P(s, 0, s["zr"] - t.firme) for s in S], dxfattribs={"layer": "EJE_3D"})
    borde = lambda s, sg: next(p for p in s["pol"] if abs(p[0] - sg * s["b"]) < 1e-9)
    pie = lambda s, sg: s["pol"][0 if sg < 0 else -1]
    hombro = lambda s, sg: s["pol"][1 if sg < 0 else -2]
    corte = lambda s, sg: pie(s, sg)[1] > hombro(s, sg)[1]
    for sg in (-1, 1):
        m.add_polyline3d([P(s, *borde(s, sg)) for s in S], dxfattribs={"layer": "BORDE_PLATAFORMA"})
        for u, v in zip(S, S[1:]):
            m.add_3dface([P(u, 0, u["zr"] - t.firme), P(v, 0, v["zr"] - t.firme), P(v, *borde(v, sg)), P(u, *borde(u, sg))], dxfattribs={"layer": "SUP_PLATAFORMA"})
            c = corte(v, sg) if corte(u, sg) == corte(v, sg) else corte(max((u, v), key=lambda s: abs(pie(s, sg)[0])), sg)
            if hombro(u, sg) != borde(u, sg) or hombro(v, sg) != borde(v, sg):
                m.add_3dface([P(u, *borde(u, sg)), P(v, *borde(v, sg)), P(v, *hombro(v, sg)), P(u, *hombro(u, sg))], dxfattribs={"layer": "SUP_PLATAFORMA"})
            m.add_3dface([P(u, *hombro(u, sg)), P(v, *hombro(v, sg)), P(v, *pie(v, sg)), P(u, *pie(u, sg))],
                         dxfattribs={"layer": "SUP_TALUD_DESMONTE" if c else "SUP_TALUD_TERRAPLEN"})
            m.add_line(P(u, *pie(u, sg)), P(v, *pie(v, sg)), dxfattribs={"layer": "CABEZA_DESMONTE" if c else "PIE_TERRAPLEN"})
    d.saveas(r("explanacion_3d.dxf"))
    # --- tablas
    with open(r("cubicacion.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["pk", "area_desmonte_m2", "area_terraplen_m2", "vol_desmonte_m3", "vol_terraplen_m3", "acum_desmonte_m3",
                    "acum_terraplen_m3", "ordenada_masas_m3", "pend_izq_%", "pend_der_%", "ocupacion_izq_m", "ocupacion_der_m"])
        for s in S:
            w.writerow([fpk(s["pk"]), *(f"{v:.2f}" for v in (s["D"], s["T"], s["vd"], s["vt"], s["ad"], s["at"], s["ad"] * cp - s["at"],
                        s["iz"], s["de"], -s["pol"][0][0], s["pol"][-1][0]))])
    alt = lambda s, sg: pie(s, sg)[1] - hombro(s, sg)[1]
    hd = max((alt(s, g), s["pk"]) for s in S for g in (-1, 1)); ht = max((-alt(s, g), s["pk"]) for s in S for g in (-1, 1))
    oc = sum((v["pk"] - u["pk"]) * sum(abs(pie(s, g)[0]) for s in (u, v) for g in (-1, 1)) / 2 for u, v in zip(S, S[1:]))
    R = dict(neto=V["D"] * cp - V["T"], hd=hd, ht=ht, oc=oc)
    T = tramos_sin_visibilidad(vis)
    textov = "\n".join(f"- INCUMPLE: PK {fpk(a)} a {fpk(b)}, sentido de PK {'creciente' if g > 0 else 'decreciente'}: "
                       f"{d:.0f} m disponibles de {n:.0f} necesarios" for a, b, g, d, n in T) or "- CUMPLE en los dos sentidos"
    with open(r("visibilidad.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["pk", "sentido", "distancia_parada_m", "visible_m (hasta la mayor de las dos)", "distancia_parada_V85_m"])
        w.writerows([fpk(p), "creciente" if g > 0 else "decreciente", f"{n:.1f}", "fuera del eje" if d is None else f"{d:.1f}", "" if m is None else f"{m:.1f}"] for p, g, n, d, m in vis)
    with open(r("resumen_cubicacion.md"), "w", encoding="utf-8") as f:
        f.write(f"""# Cubicacion

Terreno: {ter.nombre}. Longitud {eje.longitud:.2f} m, {len(S)} perfiles.

Seccion: carriles {t.carril:g} m, arcenes {t.arcen:g} m, berma {t.berma:g} m, cuneta {t.cuneta:g} m, firme {t.firme:g} m.
Taludes H:V: desmonte {t.desmonte:g}:1, terraplen {t.terraplen:g}:1. Bombeo {t.bombeo:g} %.

| Concepto | Semisuma de areas | Con correccion por curvatura |
|---|---|---|
| Desmonte (m3) | {V['D']:.0f} | {V['Dc']:.0f} |
| Terraplen (m3) | {V['T']:.0f} | {V['Tc']:.0f} |
| Tierra vegetal, aparte (m3) | {V['V']:.0f} | |

- Balance con coeficiente de paso {cp:g}: **{abs(R['neto']):.0f} m3 de {'sobrante (a vertedero)' if R['neto'] > 0 else 'falta (prestamos)'}**
- Mayor altura de talud en desmonte: {hd[0]:.1f} m (PK {fpk(hd[1])}); en terraplen: {ht[0]:.1f} m (PK {fpk(ht[1])})
- Superficie ocupada en planta: {oc:.0f} m2

## Seccion frente a la norma

{chr(10).join(f"- {a}: {b}" for a, b in sec)}

## Visibilidad de parada (3.2)

{textov}

Simulada con el ojo a 1,10 m y el obstaculo a 0,50 m, en tres puntos del carril, sin vegetacion, barreras ni edificios.

## Hipotesis y limites

- Volumenes geometricos; sin saneos, bermas intermedias ni clasificacion del material (roca, ripable, tierra).
- El coeficiente de paso y los taludes deben salir del estudio geotecnico.
- Firme, cuneta, tierra vegetal y sobreancho solo si se indican.
- La tierra vegetal se mide aparte: se descuenta del desmonte y se repone bajo el terraplen.
- Peralte segun 4.7.2 y figura 4.6: gira alrededor del eje, con las rectas de longitud limitada segun las figuras 4.9 y 4.10.
""")
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(13, 12), layout="constrained"); g = fig.add_gridspec(3, 2, height_ratios=[1, 1, 1.1])
    def mixta(s): return min(s["D"], s["T"])
    el = [("Mayor desmonte", max(S, key=lambda s: s["D"])), ("Mayor terraplén", max(S, key=lambda s: s["T"])), ("A media ladera", max(S, key=mixta))]
    for (n, s), c in zip(el, ((0, 0), (0, 1), (1, 0))):
        a = fig.add_subplot(g[c]); l0, l1, q, *_ = lim(s); o = s["of"][q]; z = s["zt"][q]
        e = np.interp(o, *np.array(s["pol"]).T); de = (o >= s["pol"][0][0]) & (o <= s["pol"][-1][0])
        a.fill_between(o, z, e, where=de & (e < z), color="#d9a066", alpha=.6); a.fill_between(o, z, e, where=de & (e > z), color="#8fb573", alpha=.6)
        a.plot(o, z, color="#5b4630"); a.plot(*np.array(s["pol"]).T, color="#c0261f", lw=2); a.set_aspect("equal"); a.grid(alpha=.3)
        a.set_title(f"{n}: PK {fpk(s['pk'])}\nD = {s['D']:.1f} m²   T = {s['T']:.1f} m²", fontsize=11)
    pk = [s["pk"] for s in S]
    a = fig.add_subplot(g[1, 1]); a.fill_between(pk, [s["D"] for s in S], color="#d9a066", label="Desmonte"); a.fill_between(pk, [-s["T"] for s in S], color="#8fb573", label="Terraplén")
    a.axhline(0, color="k", lw=.8); a.set(title="Áreas por perfil (m²)", xlabel="PK (m)"); a.legend(); a.grid(alpha=.3)
    a = fig.add_subplot(g[2, :]); a.plot(pk, [s["ad"] * cp - s["at"] for s in S], color="#1f5f99", lw=2); a.axhline(0, color="k", lw=.8)
    a.set(title=f"Diagrama de masas (coeficiente de paso {cp:g})", xlabel="PK (m)", ylabel="Volumen acumulado (m³)", xlim=(0, eje.longitud)); a.grid(alpha=.3)
    fig.savefig(r("vista_secciones.png"), dpi=100); plt.close(fig)
    return R


def main():
    p = argparse.ArgumentParser(description="Secciones transversales y cubicacion")
    p.add_argument("vertices"); p.add_argument("rasante"); p.add_argument("--mdt", required=True)
    p.add_argument("--vp", type=int, default=60); p.add_argument("--radio", type=float); p.add_argument("--paso", type=float, default=20)
    for f, v in Tipo().__dict__.items():
        p.add_argument("--" + f, type=float, default=None if f == "berma" else v)
    p.add_argument("--coef-paso", type=float, default=1.0, help="m3 de terraplen por m3 de desmonte")
    p.add_argument("--salida", default="salida_secciones")
    a = p.parse_args()
    try:
        eje = Eje(leer(a.vertices, a.radio), a.vp); ter = leer_mdt(a.mdt)
        with open(a.rasante, newline="", encoding="utf-8-sig") as f:
            ras = Rasante([(float(q["pk"]), float(q["z"]), float(q["Kv"]) if (q.get("Kv") or "").strip() else None) for q in csv.DictReader(f)], a.vp)
        if abs(ras.pk[-1] - eje.longitud) > .01:
            raise ErrorTrazado(f"la rasante acaba en {ras.pk[-1]:.3f} y el eje en {eje.longitud:.3f}")
        if a.berma is None:
            a.berma = TABLA_7_1[a.vp][4]
        t = Tipo(**{f: getattr(a, f) for f in Tipo().__dict__})
        S, V = cubicar(eje, ras, ter, t, a.paso)
        eje.carril = t.carril; vis = visibilidad(eje, ras, ter, t); sec = comprobar_seccion(eje, t, ras=ras)
        R = exportar(eje, ras, ter, t, S, V, a.salida, a.coef_paso, vis, sec)
    except ErrorTrazado as e:
        sys.exit(f"No se puede cubicar: {e}")
    print(f"{len(S)} perfiles. Desmonte {V['D']:.0f} m3, terraplen {V['T']:.0f} m3 (con curvatura {V['Dc']:.0f} y {V['Tc']:.0f})")
    print(f"Balance {R['neto']:+.0f} m3. Taludes: desmonte {R['hd'][0]:.1f} m en {fpk(R['hd'][1])}, terraplen {R['ht'][0]:.1f} m en {fpk(R['ht'][1])}. Ocupacion {R['oc']:.0f} m2")

    for e, x in sec:
        print(f"  {e:9} {x}")
    T = tramos_sin_visibilidad(vis)
    print("Visibilidad de parada: " + ("cumple en los dos sentidos" if not T else f"INCUMPLE en {len(T)} tramos"))
    for g, x in sin_eje(vis).items():
        print(f"  sin comprobar los ultimos {x:.0f} m del sentido PK {'creciente' if g > 0 else 'decreciente'}, por falta de eje")
    for x, y, g, d, n in T:
        print(f"  PK {fpk(x)} a {fpk(y)}, PK {'creciente' if g > 0 else 'decreciente'}: {d:.0f} de {n:.0f} m")


if __name__ == "__main__":
    main()
