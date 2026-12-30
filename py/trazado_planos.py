#!/usr/bin/env python3
"""
trazado_planos.py - Planos A3 con cajetin (DXF con presentaciones a escala y un PDF listo para imprimir).
Necesita en la misma carpeta los demas trazado_*.py.  pip install ezdxf matplotlib scipy

USO
  python trazado_planos.py vertices.csv rasante.csv --mdt mdt.asc --vp 60 --datos proyecto.json
  (con --anejos genera ademas los anejos en Word; ver trazado_anejos.py)

proyecto.json (todo opcional): titulo, centro, asignatura, autor, fecha, cartografia, equidistancia, coef_paso, seccion
  seccion: {"carril": 3.5, "arcen": 1.5, "berma": 0.75, "cuneta": 0, "firme": 0, "desmonte": 1, "terraplen": 1.5}
"""
import argparse, csv, json, math, os, sys
from datetime import date
import numpy as np
import ezdxf
from ezdxf.enums import TextEntityAlignment as TA
import trazado_planta as TP
import trazado_secciones as TS
from trazado_planta import Eje, ErrorTrazado, fpk, leer, peralte
from trazado_alzado import Rasante, leer_mdt
from trazado_montar import montar

W, H = 420.0, 297.0                                       # A3 apaisado
X0, X1, Y0, Y1, YC = 20.0, 410.0, 10.0, 287.0, 32.0       # marco y techo del cajetin
VW, VH = X1 - X0, Y1 - YC


def num(v, d=2):
    s = f"{v:,.{d}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def calcular(vertices, rasante, mdt, vp, datos, radio=None, paso=20.0):
    eje = Eje(leer(vertices, radio), vp); ter = leer_mdt(mdt)
    with open(rasante, newline="", encoding="utf-8-sig") as f:
        ras = Rasante([(float(q["pk"]), float(q["z"]), float(q["Kv"]) if (q.get("Kv") or "").strip() else None) for q in csv.DictReader(f)], vp)
    if abs(ras.pk[-1] - eje.longitud) > .01:
        raise ErrorTrazado(f"la rasante acaba en {ras.pk[-1]:.3f} y el eje en {eje.longitud:.3f}")
    return montar(eje, ter, ras, vp, datos, paso)


# ------------------------------------------------------------------ hoja
class Plano:
    def __init__(self, D, capas):
        self.D = D; self.doc = ezdxf.new("R2010", setup=True); self.doc.units = ezdxf.units.M; self.ms = self.doc.modelspace()
        self.doc.styles.get("Standard").dxf.font = "LiberationSans-Regular.ttf"
        for n, (c, lw, lt) in {**capas, "MARCO": (7, 35, "CONTINUOUS"), "CAJETIN": (7, 18, "CONTINUOUS"), "VENTANA": (9, 0, "CONTINUOUS")}.items():
            self.doc.layers.add(n, color=c, lineweight=lw, linetype=lt)
        self.doc.layers.get("VENTANA").off()
        self.hojas = []

    def texto(self, sp, s, p, h, al=TA.MIDDLE_LEFT, rot=0, capa="CAJETIN"):
        return sp.add_text(s, height=h, rotation=rot, dxfattribs={"layer": capa}).set_placement(p, align=al)

    def hoja(self, nombre, num_plano, titulo, escala):
        l = self.doc.layouts.new(nombre); l.page_setup(size=(W, H), margins=(0, 0, 0, 0), units="mm")
        for v in list(l.query("VIEWPORT")):
            if v.dxf.id != 1:
                l.delete_entity(v)
        self.hojas.append((l, num_plano, titulo, escala)); return l

    def ventana(self, l, x, y, w, h, objetivo, esc, giro=0, congelar=()):
        """esc = metros de modelo por mm de papel."""
        v = l.add_viewport(center=(x + w / 2, y + h / 2), size=(w, h), view_center_point=(0, 0), view_height=h * esc, status=2)
        v.dxf.view_target_point = (objetivo[0], objetivo[1], 0); v.dxf.view_twist_angle = giro; v.dxf.layer = "VENTANA"
        if congelar:
            v.frozen_layers = list(congelar)
        return v

    def cajetines(self, totales):
        d = self.D["datos"]
        for l, n, tit, esc in self.hojas:
            i = totales[n].index((id(self), l.name)) + 1; N = len(totales[n])
            r = lambda x0, y0, x1, y1, c="CAJETIN": l.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": c})
            r(X0, Y0, X1, Y1, "MARCO"); r(X0, Y0, X1, YC, "MARCO")
            c = [X0, 105, 225, 320, 345, 380, X1]
            for x in c[1:-1]:
                l.add_line((x, Y0), (x, YC), dxfattribs={"layer": "CAJETIN"})
            def celda(k, rot, a, b="", h=3):
                self.texto(l, rot, (c[k] + 1.5, YC - 3), 1.6); an = c[k+1] - c[k] - 3
                for s, y in ((a, YC - 10), (b, YC - 16.5)):
                    if s:
                        self.texto(l, s, (c[k] + 1.5, y), min(h, an / (len(s) * .72)))
            celda(5, "PLANO Nº", str(n), h=4.5); self.texto(l, f"Hoja {i} de {N}", (c[5] + 1.5, YC - 17.5), 2.6)
            celda(0, "CENTRO", d.get("centro", ""), d.get("asignatura", "")); celda(1, "PROYECTO", d.get("titulo", ""), "Autor: " + (d.get("autor") or "[completar]"))
            celda(2, "PLANO", tit, h=3.5); celda(3, "ESCALA", esc.split("\n")[0], (esc.split("\n") + [""])[1]); celda(4, "FECHA", d.get("fecha", ""))


def norte(P, l, x, y, giro):
    a = math.radians(giro + 90); c, s = math.cos(a), math.sin(a); q = lambda u, v: (x + u * c - v * s, y + u * s + v * c)
    l.add_lwpolyline([q(9, 0), q(-6, 3.5), q(-3, 0), q(-6, -3.5)], close=True, dxfattribs={"layer": "CAJETIN"})
    P.texto(l, "N", q(12, 0), 3.5, TA.MIDDLE_CENTER)


# ------------------------------------------------------------------ 1 y 2: planta
def tramos(L, m=340.0):
    n = math.ceil(L / m - 1e-9); m = m if n > 1 else L
    return [(i * m, min(L, (i + 1) * m)) for i in range(n)]


def planta(D, dren=None):
    """Planos 1 y 2; con los resultados del drenaje, la planta de drenaje (plano 6)."""
    import contourpy
    from scipy.spatial import cKDTree
    eje, ter, S, t = D["eje"], D["ter"], D["S"], D["t"]
    P = Plano(D, {"CURVAS_NIVEL": (33, 5, "CONTINUOUS"), "CURVAS_MAESTRAS": (34, 18, "CONTINUOUS"), "COTAS_CURVAS": (34, 0, "CONTINUOUS"),
                  "EJE": (1, 35, "CONTINUOUS"), "PLATAFORMA": (7, 25, "CONTINUOUS"), "CABEZA_DESMONTE": (30, 18, "CONTINUOUS"), "PIE_TERRAPLEN": (94, 18, "CONTINUOUS"),
                  "TALUDES": (8, 0, "CONTINUOUS"), "PK": (7, 13, "CONTINUOUS"), "SINGULARES": (5, 13, "CONTINUOUS"), "VERTICES": (6, 9, "DASHED"),
                  "CUADRICULA": (8, 0, "CONTINUOUS"), "GENERAL": (7, 18, "CONTINUOUS"),
                  **({"CUENCAS": (140, 18, "DASHED"), "CUNETAS": (150, 35, "CONTINUOUS"), "OBRAS_TRANSVERSALES": (30, 35, "CONTINUOUS"), "ARQUETAS": (30, 25, "CONTINUOUS"), "ROTULOS_DRENAJE": (5, 13, "CONTINUOUS")} if dren else {})})
    ms = P.ms; eq = float(D["datos"].get("equidistancia", 1)); tr = cKDTree(D["xy"])
    cg = contourpy.contour_generator(ter.x, ter.y, np.ma.masked_invalid(ter.Z))
    for z in np.arange(math.ceil(np.nanmin(ter.Z) / eq) * eq, np.nanmax(ter.Z), eq):
        ma = abs(z / (5 * eq) - round(z / (5 * eq))) < 1e-6
        for c in cg.lines(z):
            for u in np.split(c, np.where(np.diff((tr.query(c)[0] < 260).astype(int)))[0] + 1):
                if len(u) < 3 or tr.query(u[0])[0] >= 260:
                    continue
                ms.add_lwpolyline(u, dxfattribs={"layer": "CURVAS_MAESTRAS" if ma else "CURVAS_NIVEL", "elevation": float(z)})
                q = np.r_[0, np.cumsum(np.hypot(*np.diff(u, axis=0).T))]
                for d in np.arange(60, q[-1], 220):
                    i = min(int(np.searchsorted(q, d)), len(u) - 2); j = min(i + 3, len(u) - 1); a = math.degrees(math.atan2(*(u[j] - u[max(0, i - 3)])[::-1]))
                    P.texto(ms, num(z, 0 if z == int(z) else 1), u[i], 2, TA.MIDDLE_CENTER, a if -90 < a <= 90 else a - 180, "COTAS_CURVAS")
    ms.add_lwpolyline([(v["x"], v["y"]) for v in eje.v], dxfattribs={"layer": "VERTICES"})
    fino = np.unique(np.r_[np.arange(0, eje.longitud, 1.), eje.longitud])
    so = {s: TS.sobreancho(eje, s, t.vehiculo) for s in fino}
    linea = lambda o, capa: ms.add_lwpolyline([eje.en(s, o + float(np.sign(o)) * so[s])[:2] for s in fino], dxfattribs={"layer": capa})
    linea(0, "EJE"); b = t.carril + t.arcen
    for o in (-b, -t.carril, t.carril, b):
        linea(o, "PLATAFORMA")
    pie = lambda s, g: s["pol"][0 if g < 0 else -1]; hom = lambda s, g: s["pol"][1 if g < 0 else -2]
    for g in (-1, 1):
        for u, v in zip(S, S[1:]):
            m = max((u, v), key=lambda s: abs(pie(s, g)[0])); corte = pie(m, g)[1] > hom(m, g)[1]
            ms.add_line(TS.mundo(u, pie(u, g)[0]), TS.mundo(v, pie(v, g)[0]), dxfattribs={"layer": "CABEZA_DESMONTE" if corte else "PIE_TERRAPLEN"})
            for k in range(8):                            # peine de talud, desde la parte alta
                f = k / 8; s = u["pk"] + (v["pk"] - u["pk"]) * f; a, c = (hom(u, g)[0]*(1-f) + hom(v, g)[0]*f, pie(u, g)[0]*(1-f) + pie(v, g)[0]*f)
                if corte:
                    a, c = c, a
                if abs(c - a) > .6:
                    ms.add_line(eje.en(s, a)[:2], eje.en(s, a + (c - a) * (.9 if k % 2 == 0 else .45))[:2], dxfattribs={"layer": "TALUDES"})
    def rot(pk, s, capa, lado, d, h):
        p, q, r = (np.array(eje.en(pk, lado * o)[:2]) for o in (b, b + d, b + d + h * .5))
        ms.add_line(p, q, dxfattribs={"layer": capa}); a = math.degrees(math.atan2(*(q - p)[::-1])) % 360; inv = 90 < a < 270
        P.texto(ms, s, r, h, TA.MIDDLE_RIGHT if inv else TA.MIDDLE_LEFT, a - 180 if inv else a, capa)
    u = np.linalg.eigh(np.cov(D["xy"].T))[1][:, 1]; u = u * (1 if u @ (D["xy"][-1] - D["xy"][0]) >= 0 else -1); tg = math.degrees(math.atan2(u[1], u[0]))
    for s in np.arange(0, eje.longitud, 20):
        if s % 100 == 0:
            rot(s, fpk(s)[:-4], "PK", 1, 12, 3)
        else:
            ms.add_line(eje.en(s, -1.5)[:2], eje.en(s, 1.5)[:2], dxfattribs={"layer": "PK"})
        if s % 200 == 0:
            q = eje.en(s, 65)[:2]; ms.add_circle(eje.en(s)[:2], 8, dxfattribs={"layer": "GENERAL"})
            P.texto(ms, fpk(s)[:-4], q, 13, TA.MIDDLE_CENTER, tg, "GENERAL")
    ab = {"recta": "R", "clotoide": "CL", "circular": "C"}
    for e, f in zip(eje.elementos, eje.elementos[1:]):
        rot(f.pk, f"{ab[e.tipo]}-{ab[f.tipo]}  {fpk(f.pk).replace('.', ',')}", "SINGULARES", -1, 20, 2.5)
    for e in eje.elementos:
        if e.tipo != "recta":
            x, y, th, k = eje.en(e.pk + e.L / 2, (-1 if e.k0 + e.k1 < 0 else 1) * -28); a = math.degrees(th)
            P.texto(ms, f"R = {num(1/abs(e.k0), 0)} m" if e.tipo == "circular" else f"A = {num(e.A, 0)}", (x, y), 3.5, TA.MIDDLE_CENTER, a, "SINGULARES")
    lo, hi = D["xy"].min(0) - 250, D["xy"].max(0) + 250
    for x in np.arange(math.ceil(lo[0] / 100) * 100, hi[0], 100):
        for y in np.arange(math.ceil(lo[1] / 100) * 100, hi[1], 100):
            if tr.query((x, y))[0] < 260:
                ms.add_line((x - 4, y), (x + 4, y), dxfattribs={"layer": "CUADRICULA"}); ms.add_line((x, y - 4), (x, y + 4), dxfattribs={"layer": "CUADRICULA"})
                P.texto(ms, f"X={x:.0f}", (x + 1, y + 1.6), 1.6, capa="CUADRICULA"); P.texto(ms, f"Y={y:.0f}", (x + 1, y - 1.6), 1.6, capa="CUADRICULA")
    # --- hoja general, girada para que el eje quede tendido
    q = D["xy"]; w_, U = np.linalg.eigh(np.cov(q.T)); u = U[:, 1] * (1 if U[:, 1] @ (q[-1] - q[0]) >= 0 else -1); th = math.degrees(math.atan2(u[1], u[0]))
    R = np.array([[u[0], u[1]], [-u[1], u[0]]]); g = q @ R.T; ce = (g.max(0) + g.min(0)) / 2 @ R; ext = np.ptp(g, axis=0) + 160
    E = next((e for e in (1000, 2000, 2500, 5000, 10000, 20000, 50000) if ext[0] / VW * 1000 <= e and ext[1] / VH * 1000 <= e), 100000)
    l = P.hoja("6.1 Drenaje general" if dren else "1.1 Planta general", 6 if dren else 1, "Planta general de drenaje" if dren else "Planta general", f"1:{num(E, 0)}")
    P.ventana(l, X0, YC, VW, VH, ce, E / 1000, -th, ["PK", "SINGULARES", "CUADRICULA", "COTAS_CURVAS", "TALUDES"]); norte(P, l, X1 - 18, Y1 - 22, -th)
    if dren:
        return _drenaje(P, D, dren)
    l = P.hoja("1.2 Alineaciones", 1, "Estado de alineaciones", "Sin escala"); P.texto(l, "ESTADO DE ALINEACIONES EN PLANTA", (X0 + 8, Y1 - 10), 4)
    cab = ["Tipo", "PK", "Longitud (m)", "X (m)", "Y (m)", "Azimut (gon)", "Radio (m)", "A"]; cx = [8, 55, 105, 150, 200, 255, 305, 350]; y = Y1 - 24; h = min(8, (VH - 60) / (len(eje.elementos) + 2))
    fil = [[e.tipo.capitalize(), fpk(e.pk).replace(".", ","), num(e.L, 3), num(e.x, 3).replace(".", ""), num(e.y, 3).replace(".", ""), num(TP.azimut_gon(e.th), 4),
            num(-1 / (e.k0 or e.k1), 0) if e.tipo != "recta" else "∞", num(e.A, 0) if e.A else ""] for e in eje.elementos]
    x, yy, a, _ = eje.en(eje.longitud); fil.append(["Final", fpk(eje.longitud).replace(".", ","), "", num(x, 3).replace(".", ""), num(yy, 3).replace(".", ""), num(TP.azimut_gon(a), 4), "", ""])
    for n, f in enumerate([cab] + fil):
        for a, t_ in zip(cx, f):
            P.texto(l, t_, (X0 + a, y), min(3, h * .5))
        l.add_line((X0 + 6, y - h / 2), (X0 + 375, y - h / 2), dxfattribs={"layer": "CAJETIN", "lineweight": 25 if n == 0 else 5}); y -= h
    for t_ in ("Radio positivo a derechas y negativo a izquierdas, en el sentido de PK crecientes.", f"Coordenadas {D['datos'].get('sistema', 'REGCAN95 UTM 28N')}. Equidistancia de curvas {num(eq, 0 if eq == int(eq) else 1)} m.",
               f"Cartografía: {D['datos'].get('cartografia', D['ter'].nombre)}."):
        y -= 6; P.texto(l, t_, (X0 + 8, y), 2.6)
    _detalle(P, eje, 2, "Planta de trazado")
    return P


def _detalle(P, eje, n, titulo, congelar=("GENERAL",)):
    for i, (a, z) in enumerate(tramos(eje.longitud)):
        q = np.array([eje.en(s)[:2] for s in np.linspace(a, z, 40)]); th = math.degrees(math.atan2(*(q[-1] - q[0])[::-1])); r = math.radians(-th)
        R = np.array([[math.cos(r), -math.sin(r)], [math.sin(r), math.cos(r)]]); g = q @ R.T; ce = (g.max(0) + g.min(0)) / 2 @ R
        l = P.hoja(f"{n}.{i+1 if n == 2 else i+2} Planta", n, titulo, "1:1.000"); P.ventana(l, X0, YC, VW, VH, ce, 1, -th, list(congelar)); norte(P, l, X1 - 18, Y1 - 22, -th)
        P.texto(l, f"PK {fpk(a)[:-4]} a {fpk(z)[:-4]}", (X0 + 4, Y1 - 7), 3.5)


def _drenaje(P, D, R):
    ms = P.ms; T = lambda s, p, h=2.5, rot=0: P.texto(ms, s, p, h, TA.MIDDLE_LEFT, rot, "ROTULOS_DRENAJE")
    for c in R["cuencas"]:
        ms.add_lwpolyline(c["pts"], close=True, dxfattribs={"layer": "CUENCAS"}); x, y = np.mean(c["pts"], 0)
        P.texto(ms, c["nom"], (x, y + 7), 9, TA.MIDDLE_CENTER, 0, "CUENCAS"); P.texto(ms, f"Q100 = {num(c['Q'])} m³/s", (x, y - 7), 7, TA.MIDDLE_CENTER, 0, "CUENCAS")
    for c in R["cunetas"]:
        ms.add_lwpolyline(c["pts"], dxfattribs={"layer": "CUNETAS"}); p = np.array(c["pts"]); k = max(1, len(p) // 2); d = p[k] - p[k-1]; a = math.degrees(math.atan2(d[1], d[0])); a = a - 180 if a > 90 else a + 180 if a <= -90 else a
        lado = -1 if c["lado"] == "derecha" else 1; q = p[k] + lado * 5 * np.array([-d[1], d[0]]) / max(1e-9, np.hypot(*d)); P.texto(ms, c["nom"], tuple(q), 2.5, TA.MIDDLE_CENTER, a, "ROTULOS_DRENAJE")
    for o in R["odt"]:
        ms.add_lwpolyline(o["pl"], close=True, dxfattribs={"layer": "OBRAS_TRANSVERSALES"}); a, b = np.array(o["pts"][0][:2]), np.array(o["pts"][1][:2]); u = (a - b) / max(1e-9, np.hypot(*(a - b))); q = a + u * 4; g = math.degrees(math.atan2(u[1], u[0])); inv = not -90 < g <= 90
        P.texto(ms, o["rot"], tuple(q), 3, TA.MIDDLE_RIGHT if inv else TA.MIDDLE_LEFT, g - 180 if inv else g, "ROTULOS_DRENAJE")
    for r in R["arq"]:
        x, y = r["p"][:2]; ms.add_lwpolyline([(x-.6, y-.6), (x+.6, y-.6), (x+.6, y+.6), (x-.6, y+.6)], close=True, dxfattribs={"layer": "ARQUETAS"}); T(r["nom"], (x + 1.5, y + 1.5))
    _detalle(P, D["eje"], 6, "Planta de drenaje", ("GENERAL", "SINGULARES", "VERTICES"))
    return P


# ------------------------------------------------------------------ 3: longitudinal
def longitudinal(D):
    eje, ras, f, zt, zr = (D[k] for k in ("eje", "ras", "f", "zt", "zr"))
    P = Plano(D, {"TERRENO": (94, 25, "CONTINUOUS"), "RASANTE": (1, 35, "CONTINUOUS"), "VERTICES_RASANTE": (8, 9, "DASHED"), "GUITARRA": (7, 13, "CONTINUOUS"),
                  "ORDENADAS": (9, 0, "CONTINUOUS"), "TEXTOS": (7, 9, "CONTINUOUS"), "DIAGRAMAS": (5, 25, "CONTINUOUS")}); ms = P.ms
    T = tramos(eje.longitud); alt = 11.5; filas = ["PK", "Cota de terreno", "Cota de rasante", "Desmonte", "Terraplén", "Curvatura en planta", "Peraltes (%)"]; hg = alt * len(filas); libre = VH - hg - 34
    rng = []
    for a, z in T:
        m = (f >= a - 1e-6) & (f <= z + 1e-6); rng.append((min(zt[m].min(), zr[m].min()), max(zt[m].max(), zr[m].max())))
    EV = next((e for e in (100, 200, 250, 500, 1000) if all((q - p) * 1000 / e + 5000 / e <= libre for p, q in rng)), 2000); ev = 1000 / EV
    txt = lambda s, p, h=2, r=0, al=TA.MIDDLE_CENTER, c="TEXTOS": P.texto(ms, s, p, h, al, r, c)
    kmax = max([abs(e.k0) for e in eje.elementos] + [1e-9])
    for i, ((a, z), (z0, z1)) in enumerate(zip(T, rng)):
        by = -400.0 * i; pc = math.floor(z0 / 5) * 5; Y = lambda c: by + hg + (c - pc) * ev; X = lambda s: s - a; L = z - a
        m = (f >= a - 1e-6) & (f <= z + 1e-6); s = np.unique(np.r_[np.arange(a, z, 1.), z])
        ms.add_lwpolyline([(X(u), Y(v)) for u, v in zip(f[m], zt[m])], dxfattribs={"layer": "TERRENO"})
        ms.add_lwpolyline([(X(u), Y(v)) for u, v in zip(s, ras.z(s))], dxfattribs={"layer": "RASANTE"})
        techo = by + VH - 26
        for c in np.arange(pc, z1 + 5, 5):
            if Y(c) < techo:
                ms.add_line((0, Y(c)), (L, Y(c)), dxfattribs={"layer": "ORDENADAS"}); c > pc and txt(num(c, 0), (-2, Y(c)), al=TA.MIDDLE_RIGHT)
        txt(f"P.C. {num(pc, 0)} m", (-22, by + hg + 3), 2.2)
        for n, i_ in enumerate(ras.i):
            u, v = max(a, ras.pk[n]), min(z, ras.pk[n+1])
            if v - u > 45:
                txt(f"{'+' if i_ >= 0 else '−'}{num(abs(i_)*100)} %   en {num(ras.pk[n+1]-ras.pk[n], 0)} m", (X((u + v) / 2), techo - 3), 2.5, c="RASANTE")
        for q in ras.ac:
            if a <= q["pk"] < z or (q["pk"] == z == eje.longitud):
                xx = min(max(X(q["pk"]), 28), L - 28); zv = ras.zv[q["n"]]
                txt(f"PK {fpk(q['pk'])[:-4]}   Zv = {num(zv)}", (xx, techo + 17), 2.2); txt(f"Kv = {num(q['K'], 0)}   L = {num(q['L'], 1)}   T = {num(q['L']/2, 1)}", (xx, techo + 13), 2.2)
                txt(f"θ = {num(abs(q['th'])*100)} %   d = {num(q['L']**2/(8*q['K']), 3)}", (xx, techo + 9), 2.2)
            for u in (q["pk"] - q["L"] / 2, q["pk"] + q["L"] / 2):
                if a <= u <= z:
                    ms.add_line((X(u), Y(float(ras.z(u)))), (X(u), techo + 5), dxfattribs={"layer": "VERTICES_RASANTE"})
        for n in range(len(filas) + 1):
            ms.add_line((-45, by + hg - n * alt), (L, by + hg - n * alt), dxfattribs={"layer": "GUITARRA"})
        for n, q in enumerate(filas):
            txt(q, (-43.5, by + hg - (n + .5) * alt), 2.4, al=TA.MIDDLE_LEFT)
        for x in (-45, 0, L):
            ms.add_line((x, by), (x, by + hg), dxfattribs={"layer": "GUITARRA"})
        for u in [*np.arange(a, z - 1e-6, D["paso"]), z]:
            if z - 6 < u < z:
                continue
            k = int(np.argmin(abs(f - u))); h = zr[k] - zt[k]; ms.add_line((X(u), by + hg), (X(u), Y(max(zt[k], zr[k]))), dxfattribs={"layer": "ORDENADAS"})
            xx = X(u) + (1.6 if u == a else -1.6 if u == z else 0)
            for n, q in enumerate((fpk(u)[:-4] if abs(u - round(u)) < 1e-6 else fpk(u)[:-1].replace(".", ","), num(zt[k]), num(zr[k]), num(-h) if h < 0 else "", num(h) if h >= 0 else "")):
                if q:
                    txt(q, (xx, by + hg - (n + .5) * alt), 1.9, 90)
        yc, yp = by + 1.5 * alt, by + .5 * alt
        ms.add_lwpolyline([(X(u), yc - eje.en(u)[3] / kmax * 4.2) for u in s], dxfattribs={"layer": "DIAGRAMAS"})
        pe = np.array([TS.pendientes(eje, u, D["t"].bombeo) for u in s])
        for c in (0, 1):
            ms.add_lwpolyline([(X(u), yp + v * .55) for u, v in zip(s, pe[:, c])], dxfattribs={"layer": "DIAGRAMAS", "color": (1, 5)[c]})
        for e in eje.elementos:
            u, v = max(a, e.pk), min(z, e.pk + e.L)
            if v - u > 14:
                txt("Recta" if e.tipo == "recta" else f"A={num(e.A, 0)}" if e.tipo == "clotoide" else f"R={num(1/abs(e.k0), 0)}", (X((u + v) / 2), yc + (3 if e.tipo == "recta" else 0)), 2)
                if e.tipo == "circular":
                    txt(f"{num(peralte(1/abs(e.k0), eje.vp), 1)} %", (X((u + v) / 2), yp), 2)
        l = P.hoja(f"3.{i+1} Longitudinal", 3, "Perfil longitudinal", f"H 1:1.000\nV 1:{num(EV, 0)}"); P.ventana(l, X0, YC, VW, VH, (-47 + VW / 2, by + VH / 2 - 2), 1)
        P.texto(l, "Peraltes: borde izquierdo en rojo, borde derecho en azul", (X1 - 4, Y1 - 4), 1.8, TA.MIDDLE_RIGHT)
    return P


# ------------------------------------------------------------------ 4: seccion tipo
def cota(P, x0, x1, y, s):
    ms = P.ms; ms.add_line((x0, y), (x1, y), dxfattribs={"layer": "COTAS"})
    for x in (x0, x1):
        ms.add_line((x, y - .12), (x, y + .12), dxfattribs={"layer": "COTAS"})
    P.texto(ms, s, ((x0 + x1) / 2, y + .16), min(.11, (x1 - x0) / max(len(s), 1) / .75), TA.MIDDLE_CENTER, capa="COTAS")


def seccion_tipo(D):
    t, eje = D["t"], D["eje"]; P = Plano(D, {"EXPLANACION": (7, 50, "CONTINUOUS"), "TERRENO": (94, 25, "DASHED"), "COTAS": (5, 9, "CONTINUOUS"), "EJE": (1, 13, "CENTER"), "TEXTOS": (7, 13, "CONTINUOUS")}); ms = P.ms
    k = min((c["R"] for c in eje.curvas), default=0); casos = [("SECCIÓN TIPO EN RECTA", -t.bombeo, -t.bombeo)]
    if k:
        p = peralte(k, eje.vp); casos.append((f"SECCIÓN TIPO EN CURVA A DERECHAS (R = {num(k, 0)} m, peralte {num(p, 1)} %)", p, -p))
    b = t.carril + t.arcen
    for n, (tit, iz, de) in enumerate(casos):
        y0 = -6.2 * n; lado = []
        for g, p in ((-1, iz), (1, de)):
            q = [(g * b, y0 + p / 100 * b)]
            if t.berma:
                q.append((g * (b + t.berma), q[-1][1] + min(-.04, p / 100) * t.berma))
            if g > 0 and t.cuneta:
                q += [(q[-1][0] + t.cuneta / 2, q[-1][1] - t.cuneta / 4), (q[-1][0] + t.cuneta, q[-1][1])]
            v = 1.2; m = (v * t.desmonte, v) if g > 0 else (v * t.terraplen, -v); q.append((q[-1][0] + g * m[0], q[-1][1] + m[1])); lado.append(q)
            x, y = (q[-1][0] + q[-2][0]) / 2, (q[-1][1] + q[-2][1]) / 2
            P.texto(ms, f"{'Desmonte' if g > 0 else 'Terraplén'} {num(t.desmonte if g > 0 else t.terraplen, 1).replace(',0', '')}H:1V", (x + g * .2, y + (-.25 if g > 0 else .3)), .13, TA.MIDDLE_LEFT if g > 0 else TA.MIDDLE_RIGHT, capa="TEXTOS")
            P.texto(ms, f"{num(abs(p), 1)} %  {'↑' if p > 0 else '↓'}", (g * t.carril / 2, y0 + p / 200 * t.carril - .22), .12, TA.MIDDLE_CENTER, capa="TEXTOS")
        ms.add_lwpolyline(lado[0][::-1] + [(0, y0)] + lado[1], dxfattribs={"layer": "EXPLANACION"})
        a, c = lado[0][-1], lado[1][-1]; ms.add_line((a[0] - .8, a[1] - .05), (c[0] + .8, c[1] + .05), dxfattribs={"layer": "TERRENO"})
        ms.add_line((0, y0 - .8), (0, y0 + 1.5), dxfattribs={"layer": "EJE"}); P.texto(ms, "Eje, giro del peralte y rasante", (.1, y0 + 1.45), .11, capa="TEXTOS")
        yc = y0 + .85
        for g in (-1, 1):
            for u, v, s in ((0, t.carril, "Carril"), (t.carril, b, "Arcén"), (b, b + t.berma, "Berma")):
                if v > u:
                    cota(P, *sorted((g * u, g * v)), yc, f"{s} {num(v-u)}")
        cota(P, -b, b, yc + .32, "")
        P.texto(ms, f"Plataforma {num(2*b)} m", (-1.2, yc + .45), .12, TA.MIDDLE_CENTER, capa="COTAS"); P.texto(ms, tit, (0, y0 + 2.2), .18, TA.MIDDLE_CENTER, capa="TEXTOS")
    l = P.hoja("4 Sección tipo", 4, "Secciones tipo", "1:50"); P.ventana(l, X0, YC, VW, VH, (0, -2.6 if len(casos) > 1 else 0), .05)
    P.texto(l, "Cotas en metros." + ("" if t.firme else " Firme sin definir: la explanada coincide con la rasante.") + ("" if t.cuneta else " Cuneta sin definir.") + (f" Explanada {num(t.firme)} m por debajo de la rasante, por el espesor del firme." if t.firme else "") + (" En curvas de radio menor de 250 m, cada carril se amplía con el sobreancho del epígrafe 7.3.5." if t.vehiculo and k and k < 250 else ""), (X0 + 4, YC + 4), 2.2)
    return P


# ------------------------------------------------------------------ 5: transversales
def transversales(D):
    P = Plano(D, {"TERRENO": (94, 18, "CONTINUOUS"), "EXPLANACION": (1, 30, "CONTINUOUS"), "EJE": (8, 5, "CENTER"), "TEXTOS": (7, 9, "CONTINUOUS")}); ms = P.ms; E = .2
    w, h = VW * E, VH * E; pag = [[]]; x = y = fila = 0.
    for s in [s for s in D["S"] if abs(s["pk"] / D["paso"] - round(s["pk"] / D["paso"])) < 1e-6 or s is D["S"][-1]]:
        a, b = s["pol"][0][0] - 3, s["pol"][-1][0] + 3; a, b = min(a, -9), max(b, 9); q = (s["of"] >= a) & (s["of"] <= b); zz = np.r_[s["zt"][q], [p[1] for p in s["pol"]]]
        an, al = b - a + 1.5, np.ptp(zz) + 5.2
        if x + an > w - 1:
            x, y, fila = 0., y + fila, 0.
        if y + al > h - 1:
            pag.append([]); x = y = fila = 0.
        pag[-1].append((s, x - a + 1, y, zz.min(), zz.max(), q)); x += an; fila = max(fila, al)
    for i, pg in enumerate(pag):
        ox = 100. * i
        for s, dx, dy, z0, z1, q in pg:
            X = lambda o: ox + dx + o; Y = lambda z: -(dy + 1.2 + z1 - z)
            ms.add_lwpolyline([(X(o), Y(z)) for o, z in zip(s["of"][q], s["zt"][q])], dxfattribs={"layer": "TERRENO"}); ms.add_lwpolyline([(X(o), Y(z)) for o, z in s["pol"]], dxfattribs={"layer": "EXPLANACION"})
            ms.add_line((X(0), Y(z1) + .6), (X(0), Y(z0) - .5), dxfattribs={"layer": "EJE"})
            for k, (tx, hh) in enumerate(((f"PK {fpk(s['pk'])[:-4] if s['pk'] == round(s['pk']) else fpk(s['pk']).replace('.', ',')}", .55), (f"Terreno {num(float(np.interp(0, s['of'], s['zt'])))}   Rasante {num(s['zr'])}", .42), (f"Desmonte {num(s['D'])} m²   Terraplén {num(s['T'])} m²", .42))):
                P.texto(ms, tx, (X(0), Y(z0) - 1.1 - .85 * k), hh, TA.MIDDLE_CENTER, capa="TEXTOS")
        l = P.hoja(f"5.{i+1} Transversales", 5, "Perfiles transversales", "1:200"); P.ventana(l, X0, YC, VW, VH, (ox + w / 2, -h / 2), E)
        if D["t"].tierra:
            P.texto(l, "Áreas sin tierra vegetal, que se mide aparte.", (X0 + 4, YC + 3), 2)
    return P


def pdf(planos, ruta):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    with PdfPages(ruta) as f:
        for P in planos:
            for l, *_ in P.hojas:
                fig = plt.figure(figsize=(W / 25.4, H / 25.4)); ax = fig.add_axes([0, 0, 1, 1])
                Frontend(RenderContext(P.doc), MatplotlibBackend(ax), Configuration(background_policy=BackgroundPolicy.WHITE)).draw_layout(l, finalize=False)
                ax.set_aspect("auto"); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off"); f.savefig(fig); plt.close(fig)


def generar(D, carpeta, con_pdf=True):
    """Escribe los DXF y el PDF; devuelve {numero de plano: hojas}."""
    os.makedirs(carpeta, exist_ok=True)
    L = [planta(D), longitudinal(D), seccion_tipo(D), transversales(D)]; N = ["1-2_planta", "3_longitudinal", "4_seccion_tipo", "5_transversales"]; tot = {}
    if D.get("dren"):
        L.append(planta(D, D["dren"])); N.append("6_drenaje")
    for P in L:
        for h in P.hojas:
            tot.setdefault(h[1], []).append((id(P), h[0].name))
    for P, n in zip(L, N):
        P.cajetines(tot)
        if "Layout1" in P.doc.layouts.names():
            P.doc.layouts.delete("Layout1")
        P.doc.saveas(os.path.join(carpeta, f"plano_{n}.dxf"))
    if con_pdf:
        pdf(L, os.path.join(carpeta, "planos.pdf"))
    return {k: len(v) for k, v in tot.items()}


def main():
    p = argparse.ArgumentParser(description="Planos A3 y anejos")
    p.add_argument("vertices"); p.add_argument("rasante"); p.add_argument("--mdt", required=True); p.add_argument("--vp", type=int, default=60); p.add_argument("--radio", type=float)
    p.add_argument("--datos"); p.add_argument("--anejos", action="store_true"); p.add_argument("--salida", default="salida_planos"); a = p.parse_args()
    d = json.load(open(a.datos, encoding="utf-8")) if a.datos else {}
    d.setdefault("fecha", date.today().strftime("%d/%m/%Y")); os.makedirs(a.salida, exist_ok=True)
    try:
        D = calcular(a.vertices, a.rasante, a.mdt, a.vp, d, a.radio)
    except ErrorTrazado as e:
        sys.exit(f"No se pueden hacer los planos: {e}")
    print("Planos:", generar(D, a.salida), "hojas en", a.salida)
    if a.anejos:
        import trazado_anejos
        trazado_anejos.generar(D, a.salida)


if __name__ == "__main__":
    main()
