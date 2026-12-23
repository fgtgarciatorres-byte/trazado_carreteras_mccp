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
from trazado_planta import Eje, ErrorTrazado, fpk, gradiente, leer, peralte
from trazado_alzado import Rasante, leer_mdt


# tabla 7.1, carretera convencional: Vp -> (carril min, carril max, arcen min, arcen max, berma min)
TABLA_7_1 = {100: (3.5, 3.5, 2.5, 2.5, 1.0), 90: (3.5, 3.5, 1.5, 1.5, 1.0), 80: (3.5, 3.5, 1.5, 1.5, 1.0), 70: (3.5, 3.5, 1.0, 1.5, .75),
             60: (3.5, 3.5, 1.0, 1.5, .75), 50: (3.0, 3.5, .5, 1.0, .5), 40: (3.0, 3.5, .5, 1.0, .5)}
FL = {40: .432, 50: .411, 60: .390, 70: .369, 80: .348, 90: .334, 100: .320}      # tabla 3.1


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
    ancho: float = 80.0        # semiancho maximo de busqueda


def pendientes(eje, pk, bombeo=2.0):
    """Pendiente transversal (%) de cada lado, + si sube hacia fuera: (izquierda, derecha)."""
    E = eje.elementos
    n = next((i for i, e in enumerate(E) if pk <= e.pk + e.L), len(E) - 1)
    e, s = E[n], pk - E[n].pk
    Ld0 = bombeo * eje.carril / gradiente(eje.vp)          # desvanecimiento del bombeo (4.7.2)

    def curva(q, k):                                      # q = peralte ya alcanzado
        ext, inte = q, -max(q, bombeo)
        return (inte, ext) if k > 0 else (ext, inte)      # k > 0: curva a izquierdas
    if e.tipo == "circular":
        return curva(peralte(1 / abs(e.k0), eje.vp), e.k0)
    if e.tipo == "clotoide":
        k = e.k0 or e.k1
        p = peralte(1 / abs(k), eje.vp)
        d, Ld = s if e.k0 == 0 else e.L - s, min(Ld0, e.L * bombeo / p)
        return curva(bombeo * d / Ld if d <= Ld else bombeo + (p - bombeo) * (d - Ld) / max(e.L - Ld, 1e-9), k)
    iz = de = -bombeo                                     # recta: el bombeo exterior se pierde antes de la curva
    for v, d in ((n + 1, e.L - s), (n - 1, s)):
        if 0 <= v < len(E) and E[v].tipo == "clotoide":
            c = E[v]; k = c.k0 or c.k1
            Ld = min(Ld0, e.L / 2)
            if d < Ld:
                q = -bombeo * d / Ld
                iz, de = (iz, q) if k > 0 else (q, de)
    return iz, de


def seccion(eje, ras, ter, t, pk, paso=0.25):
    """Explanada, taludes y areas en un PK. Desplazamientos + a la derecha."""
    x0, y0, th, k = eje.en(pk)
    n = int(round(t.ancho / paso))
    of = np.arange(-n, n + 1) * paso
    zt = ter.z(x0 + of * math.sin(th), y0 - of * math.cos(th))
    zr = float(ras.z(pk)); ze = zr - t.firme
    iz, de = pendientes(eje, pk, t.bombeo)
    lados = []
    for sg, p in ((-1, iz), (1, de)):
        b = t.carril + t.arcen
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
    A = {"D": 0., "T": 0., "Dc": 0., "Tc": 0.}
    for a1, a2, d1, d2 in zip(a, a[1:], d, d[1:]):
        tr = [(a1, a2, d1, d2)]
        if d1 * d2 < 0:
            c = a1 + (a2 - a1) * d1 / (d1 - d2)
            tr = [(a1, c, d1, 0.), (c, a2, 0., d2)]
        for u, v, p, q in tr:
            s = (v - u) * (p + q) / 2
            c = "T" if s > 0 else "D"
            A[c] += abs(s)
            w = u + (v - u) * ((p + 2 * q) / (3 * (p + q)) if p + q else .5)
            A[c + "c"] += abs(s) * (1 + k * w)            # Pappus-Guldin
    return dict(pk=pk, pol=pol, of=of, zt=zt, zr=zr, x=x0, y=y0, th=th, k=k, iz=iz, de=de, **A)


def cubicar(eje, ras, ter, t, paso=20.0):
    pks = sorted({round(float(p), 6) for p in [*np.arange(0, eje.longitud, paso), *(e.pk for e in eje.elementos), eje.longitud]})
    S = []
    for p in pks:
        if S and p - S[-1]["pk"] < .05:
            continue
        S.append(seccion(eje, ras, ter, t, min(p, eje.longitud), ))
    vd = vt = vdc = vtc = 0.
    for i, s in enumerate(S):
        if i:
            a = S[i - 1]; L = s["pk"] - a["pk"]
            s["vd"], s["vt"] = L * (a["D"] + s["D"]) / 2, L * (a["T"] + s["T"]) / 2
            vdc += L * (a["Dc"] + s["Dc"]) / 2; vtc += L * (a["Tc"] + s["Tc"]) / 2
        else:
            s["vd"] = s["vt"] = 0.
        vd += s["vd"]; vt += s["vt"]
        s["ad"], s["at"] = vd, vt
    return S, dict(D=vd, T=vt, Dc=vdc, Tc=vtc)


def visibilidad(eje, ras, ter, t, paso=10.0):
    """Visibilidad de parada (3.2) en cada carril, simulando visuales sobre plataforma, taludes y terreno.
    Devuelve [(pk, sentido, distancia de parada, visibilidad disponible hasta ese limite)]."""
    L = eje.longitud; t0 = replace(t, firme=0.0)
    ps = np.unique(np.r_[np.arange(0, L, 5.0), L]); G = []
    for p in ps:
        s = seccion(eje, ras, ter, t0, p); ox, oz = np.array(s["pol"]).T
        G.append(np.where((s["of"] >= ox[0]) & (s["of"] <= ox[-1]), np.interp(s["of"], ox, oz), s["zt"]))
    G = np.array(G); of = s["of"]
    q = np.unique(np.r_[np.arange(0, L, 1.0), L]); ax = np.array([eje.en(a) for a in q])

    def sup(p, o):
        i = np.clip(np.searchsorted(ps, p, "right") - 1, 0, len(ps) - 2); u = (p - ps[i]) / (ps[i+1] - ps[i])
        c = np.clip((o - of[0]) / (of[1] - of[0]), 0, len(of) - 1.001); j = c.astype(int); v = c - j
        return (G[i, j]*(1-v) + G[i, j+1]*v) * (1-u) + (G[i+1, j]*(1-v) + G[i+1, j+1]*v) * u

    def xy(p, o):
        x, y, th, _ = eje.en(p)
        return np.array([x + o * math.sin(th), y - o * math.cos(th)])

    def libre(p0, p1, o0, o1):
        a, b = xy(p0, o0), xy(p1, o1); za = float(sup(np.array([p0]), np.array([o0]))[0]) + 1.10
        zb = float(sup(np.array([p1]), np.array([o1]))[0]) + .50
        D = np.hypot(*(b - a)); f = np.linspace(0, 1, max(3, int(D)))[1:-1]; P = a + (b - a) * f[:, None]
        lo, hi = sorted((p0, p1)); w = ax[max(0, int(lo) - 5):int(hi) + 6]; qw = q[max(0, int(lo) - 5):int(hi) + 6]
        n = ((P[:, None, 0] - w[None, :, 0])**2 + (P[:, None, 1] - w[None, :, 1])**2).argmin(1)
        dx, dy, c, s = P[:, 0] - w[n, 0], P[:, 1] - w[n, 1], np.cos(w[n, 2]), np.sin(w[n, 2])
        return bool((sup(np.clip(qw[n] + dx*c + dy*s, 0, L), dx*s - dy*c) < za + (zb - za) * f).all())
    R = []
    for sg in (1, -1):                                    # 1: PK creciente, por la derecha del eje
        larga = np.r_[0, np.cumsum(np.diff(q) * (1 + (ax[1:, 3] + ax[:-1, 3]) / 2 * sg * t.carril / 2))]
        for p in np.arange(0, L + 1e-6, paso):
            i = float(ras.z(min(p + 1, L)) - ras.z(max(p - 1, 0))) / (min(p + 1, L) - max(p - 1, 0)) * sg
            Dp = eje.vp * 2 / 3.6 + eje.vp ** 2 / (254 * (FL[eje.vp] + i))
            s0 = np.interp(p, q, larga); disp = Dp
            for d in [*np.arange(10, Dp, 5), Dp]:
                sf = s0 + sg * d
                if not 0 <= sf <= larga[-1]:
                    disp = None if d < Dp else disp       # falta trazado para comprobarlo
                    break
                pf = float(np.interp(sf, larga, q))
                if not all(libre(p, pf, 1.5 * sg, o * sg) for o in (0.0, t.carril / 2, t.carril)):
                    disp = max(d - 5, 0); break
            R.append((float(p), sg, Dp, disp))
    return R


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


def comprobar_seccion(eje, t, l):
    c0, c1, a0, a1, b0 = TABLA_7_1[eje.vp]; o = []
    e = lambda ok, x: o.append(("CUMPLE" if ok else "INCUMPLE", x))
    e(c0 <= t.carril <= c1, f"carril {t.carril:g} m; tabla 7.1: {c0:g}" + (f" a {c1:g}" if c1 > c0 else ""))
    e(t.arcen >= a0, f"arcen {t.arcen:g} m; tabla 7.1: {a0:g}" + (f" o {a1:g}" if a1 > a0 else ""))
    e(t.berma >= b0, f"berma {t.berma:g} m; minimo {b0:g}")
    for c in eje.curvas:
        if c["R"] < 250:
            o.append(("AVISO", f"curva V{c['i']} (R = {c['R']:.0f} m): sobreancho de {l*l/(2*c['R']):.2f} m por carril (7.3.5), sin incluir en la cubicacion"))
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
    b = t.carril + t.arcen
    P = lambda s, o, z: (*mundo(s, o), z)
    m.add_polyline3d([P(s, 0, s["zr"] - t.firme) for s in S], dxfattribs={"layer": "EJE_3D"})
    borde = lambda s, sg: next(p for p in s["pol"] if abs(p[0] - sg * b) < 1e-9)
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
        w = csv.writer(f); w.writerow(["pk", "sentido", "distancia_parada_m", "visible_m (hasta la de parada)"])
        w.writerows([fpk(p), "creciente" if g > 0 else "decreciente", f"{n:.1f}", "fuera del eje" if d is None else f"{d:.1f}"] for p, g, n, d in vis)
    with open(r("resumen_cubicacion.md"), "w", encoding="utf-8") as f:
        f.write(f"""# Cubicacion

Terreno: {ter.nombre}. Longitud {eje.longitud:.2f} m, {len(S)} perfiles.

Seccion: carriles {t.carril:g} m, arcenes {t.arcen:g} m, berma {t.berma:g} m, cuneta {t.cuneta:g} m, firme {t.firme:g} m.
Taludes H:V: desmonte {t.desmonte:g}:1, terraplen {t.terraplen:g}:1. Bombeo {t.bombeo:g} %.

| Concepto | Semisuma de areas | Con correccion por curvatura |
|---|---|---|
| Desmonte (m3) | {V['D']:.0f} | {V['Dc']:.0f} |
| Terraplen (m3) | {V['T']:.0f} | {V['Tc']:.0f} |

- Balance con coeficiente de paso {cp:g}: **{abs(R['neto']):.0f} m3 de {'sobrante (a vertedero)' if R['neto'] > 0 else 'falta (prestamos)'}**
- Mayor altura de talud en desmonte: {hd[0]:.1f} m (PK {fpk(hd[1])}); en terraplen: {ht[0]:.1f} m (PK {fpk(ht[1])})
- Superficie ocupada en planta: {oc:.0f} m2

## Seccion frente a la norma

{chr(10).join(f"- {a}: {b}" for a, b in sec)}

## Visibilidad de parada (3.2)

{textov}

Simulada con el ojo a 1,10 m y el obstaculo a 0,50 m, en tres puntos del carril, sin vegetacion, barreras ni edificios.

## Hipotesis y limites

- Volumenes geometricos; sin tierra vegetal, saneos, bermas intermedias ni clasificacion del material (roca, ripable, tierra).
- El coeficiente de paso y los taludes deben salir del estudio geotecnico.
- Firme y cuneta a cero salvo que se indiquen; sin sobreancho en curva.
- Peralte segun 4.7.2 y figura 4.6: gira alrededor del eje; no se aplica el caso de recta de longitud limitada (figuras 4.9 y 4.10).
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
    p.add_argument("--vehiculo", type=float, default=10.10)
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
        eje.carril = t.carril; vis = visibilidad(eje, ras, ter, t); sec = comprobar_seccion(eje, t, a.vehiculo)
        R = exportar(eje, ras, ter, t, S, V, a.salida, a.coef_paso, vis, sec)
    except ErrorTrazado as e:
        sys.exit(f"No se puede cubicar: {e}")
    print(f"{len(S)} perfiles. Desmonte {V['D']:.0f} m3, terraplen {V['T']:.0f} m3 (con curvatura {V['Dc']:.0f} y {V['Tc']:.0f})")
    print(f"Balance {R['neto']:+.0f} m3. Taludes: desmonte {R['hd'][0]:.1f} m en {fpk(R['hd'][1])}, terraplen {R['ht'][0]:.1f} m en {fpk(R['ht'][1])}. Ocupacion {R['oc']:.0f} m2")

    for e, x in sec:
        print(f"  {e:9} {x}")
    T = tramos_sin_visibilidad(vis)
    print("Visibilidad de parada: " + ("cumple en los dos sentidos" if not T else f"INCUMPLE en {len(T)} tramos"))
    for x, y, g, d, n in T:
        print(f"  PK {fpk(x)} a {fpk(y)}, PK {'creciente' if g > 0 else 'decreciente'}: {d:.0f} de {n:.0f} m")


if __name__ == "__main__":
    main()
