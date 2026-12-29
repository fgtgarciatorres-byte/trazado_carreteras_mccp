#!/usr/bin/env python3
"""
trazado_planta.py - Trazado en planta de carreteras (rectas, clotoides y circulares)
con comprobacion de la Norma 3.1-IC (Orden FOM/273/2016), carreteras convencionales:
C-40 a C-90 (grupo 3) y C-100 (grupo 2). Los numeros de tabla y epigrafe son los de la norma.

ENTRADA
  a) CSV de vertices:  x,y,R,A1,A2
       R      radio de la curva en el vertice (vacio en el primero y el ultimo)
       A1,A2  parametros de las clotoides de entrada y salida
              vacio = el programa propone el minimo de la norma; 0 = sin clotoide
  b) GeoJSON de QGIS con una LineString (el eje dibujado a mano) y --radio R

SALIDA (carpeta --salida)
  planta.dxf            eje, vertices, PK y puntos singulares, por capas
  eje.geojson           eje para volver a cargarlo en QGIS
  vertices.csv          vertices con R, A1, A2 finales, para editarlos y repetir
  alineaciones.csv      estado de alineaciones
  replanteo.csv         puntos cada --paso metros
  comprobacion.md       comprobacion frente a la 3.1-IC

USO
  python trazado_planta.py ejemplo_vertices.csv --vp 60
  python trazado_planta.py eje_qgis.geojson --vp 60 --radio 150
"""
import argparse, csv, json, math, os, re, sys
from dataclasses import dataclass

import numpy as np

# ------------------------------------------------------------------ Norma 3.1-IC
FT = {40: .180, 50: .166, 60: .151, 70: .137, 80: .122, 90: .113, 100: .104, 110: .096, 120: .087}
RMIN = {40: 50, 50: 85, 60: 130, 70: 190, 80: 265, 90: 350, 100: 450}   # tabla 4.4
RECTA_LIMITADA = {40: 30, 50: 50, 60: 85, 70: 175, 80: 230, 90: 300, 100: 400}  # tabla 4.2


def grupo(vp):
    return 2 if vp >= 100 else 3


def r_sin_clotoide(vp):
    return 5000.0 if grupo(vp) == 2 else 2500.0      # 4.4.1


def gradiente(vp):
    """Variacion maxima de la pendiente transversal, % (4.4.3.2)."""
    return 0.86 - 0.004 * vp


def relacion_radios(R):
    """Intervalo admisible del radio siguiente (tabla 4.7)."""
    if R <= 450:
        return 50 / 77 * R + 7.8, 127 / 80 * R - 14.4
    if R <= 700:
        return 40 / 135 * R + 166.7, 110 / 25 * R - 1280
    if R <= 1800:
        return 40 / 135 * R + 166.7, math.inf
    return 700.0, math.inf


def ft(v):
    return float(np.interp(v, list(FT), list(FT.values())))


def r_bombeo(vp):
    """Radio desde el que la curva lleva bombeo y no peralte (tabla 4.5)."""
    return 7500.0 if grupo(vp) == 2 else 3500.0


def peralte(R, vp=60):
    """Peralte (%) segun el radio (tabla 4.5). Cero: la curva lleva bombeo, como una recta."""
    if R >= r_bombeo(vp):
        return 0.0
    if grupo(vp) == 2:
        return 8.0 if R <= 700 else 8 - 7.3 * (1 - 700 / R) ** 1.3 if R <= 5000 else 2.0
    if R <= 350:
        return 7.0
    if R <= 2500:
        return 7 - 6.65 * (1 - 350 / R) ** 1.9
    return 2.0


def velocidad_especifica(R, vp=60):
    """V que cumple V2 = 127 R (ft + p/100), acotada a 40-120 km/h. Solo informativa."""
    p = peralte(R, vp) / 100
    f = lambda v: v * v - 127 * R * (ft(v) + p)
    lo, hi = 40.0, 120.0
    if f(lo) >= 0:
        return lo
    if f(hi) <= 0:
        return hi
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if f(m) < 0 else (lo, m)
    return lo


def clotoide_minima(R, vp, carril):
    """Longitudes minimas (m) de una clotoide recta-circular, por criterio (4.4.3).
    La velocidad especifica es la de proyecto (4.3.2 y figura 4.4)."""
    p, ve = peralte(R, vp), vp
    J = 0.5 if ve < 80 else 0.4                       # tabla 4.6
    return {
        "aceleracion centrifuga": max(0.0, ve / (46.656 * J) * (ve * ve / R - 1.27 * p)),
        "transicion de peralte": p * carril / gradiente(vp),
        "percepcion (giro 1/18 rad)": R / 9,
        "percepcion (retranqueo 0,50 m)": 2 * math.sqrt(3 * R),
    }


# ------------------------------------------------------------------ Geometria
_GX, _GW = np.polynomial.legendre.leggauss(20)


@dataclass
class Elemento:
    tipo: str          # recta | clotoide | circular
    L: float
    k0: float          # curvatura inicial (+ izquierda)
    k1: float
    A: float = 0.0
    vertice: int = -1
    pk: float = 0.0
    x: float = 0.0
    y: float = 0.0
    th: float = 0.0    # orientacion matematica, rad

    def en(self, s):
        """(x, y, orientacion, curvatura) a distancia s del inicio del elemento."""
        ck = (self.k1 - self.k0) / self.L if self.L else 0.0
        giro = abs(self.k0 * s + ck * s * s / 2)
        n = max(1, math.ceil(giro / 0.5))
        h = s / n
        t = (np.arange(n)[:, None] + (_GX + 1) / 2) * h
        a = self.th + self.k0 * t + ck * t * t / 2
        x = self.x + float((np.cos(a) * _GW).sum()) * h / 2
        y = self.y + float((np.sin(a) * _GW).sum()) * h / 2
        return x, y, self.th + self.k0 * s + ck * s * s / 2, self.k0 + ck * s


def _clot(L, R):
    """xf, yf de una clotoide de longitud L que acaba en radio R."""
    if L <= 0:
        return 0.0, 0.0
    e = Elemento("clotoide", L, 0.0, 1 / R)
    x, y, _, _ = e.en(L)
    return x, y


def azimut_gon(th):
    return (100 - math.degrees(th) / 0.9) % 400


class ErrorTrazado(Exception):
    pass


class Eje:
    def __init__(self, vertices, vp=60, carril=3.5):
        """vertices: lista de dict x, y, R, A1, A2 (A None = automatico)."""
        if vp not in RMIN:
            raise ErrorTrazado(f"Vp {vp} no admitida; use {', '.join(map(str, RMIN))} km/h")
        if len(vertices) < 2:
            raise ErrorTrazado("hacen falta al menos dos vertices")
        self.v = [dict(v) for v in vertices]
        self.vp, self.carril = vp, carril
        self.elementos, self.curvas = [], []
        self._montar()

    def _montar(self):
        V = self.v
        P = np.array([[v["x"], v["y"]] for v in V], float)
        d = np.diff(P, axis=0)
        lon = np.hypot(d[:, 0], d[:, 1])
        if (lon < 1e-6).any():
            raise ErrorTrazado("hay dos vertices consecutivos iguales")
        az = np.arctan2(d[:, 1], d[:, 0])
        T = np.zeros((len(V), 2))
        for i in range(1, len(V) - 1):
            giro = (az[i] - az[i - 1] + math.pi) % (2 * math.pi) - math.pi
            D = abs(giro)
            if D < 1e-9:
                continue                      # vertice alineado: no hay curva
            if D > math.radians(175):
                raise ErrorTrazado(f"V{i}: giro casi de 180 grados; anada otro vertice")
            R = V[i].get("R")
            if not R or R <= 0:
                raise ErrorTrazado(f"V{i}: falta el radio")
            minimas = clotoide_minima(R, self.vp, self.carril)
            Lmin = max(minimas.values())
            omega = math.degrees(D) / 0.9
            LL = []
            for c in ("A1", "A2"):
                A = V[i].get(c)
                if A is None:
                    sin = R >= r_sin_clotoide(self.vp) or omega < 6
                    A = 0.0 if sin else math.ceil(math.sqrt(R * Lmin) / 5 - 1e-9) * 5.0
                    if not sin and A * A / R > 1.5 * Lmin:
                        A = math.ceil(math.sqrt(R * Lmin))
                V[i][c] = A
                LL.append(A * A / R)
            t1, t2 = LL[0] / (2 * R), LL[1] / (2 * R)
            if t1 + t2 > D + 1e-12:
                raise ErrorTrazado(
                    f"V{i}: las clotoides giran {math.degrees(t1+t2)/.9:.1f} gon y el vertice solo "
                    f"{omega:.1f}; reduzca A o cambie R")
            m = []
            for L, t in zip(LL, (t1, t2)):
                xf, yf = _clot(L, R)
                m.append((xf - R * math.sin(t), yf - R * (1 - math.cos(t))))
            (xm1, r1), (xm2, r2) = m
            T[i, 0] = xm1 + (R + r2 - (R + r1) * math.cos(D)) / math.sin(D)
            T[i, 1] = xm2 + (R + r1 - (R + r2) * math.cos(D)) / math.sin(D)
            self.curvas.append(dict(i=i, R=R, sg=math.copysign(1, giro), D=D, omega=omega,
                                    L1=LL[0], L2=LL[1], Dc=R * (D - t1 - t2), minimas=minimas,
                                    Lmin=Lmin, ve=velocidad_especifica(R, self.vp), p=peralte(R, self.vp)))
        cur = {c["i"]: c for c in self.curvas}
        x, y = P[0]
        pk = 0.0

        def poner(e):
            nonlocal x, y, pk
            e.x, e.y, e.pk = x, y, pk
            self.elementos.append(e)
            x, y, _, _ = e.en(e.L)
            pk += e.L

        for i in range(len(V) - 1):
            r = lon[i] - T[i, 1] - T[i + 1, 0]
            if r < -1e-4:
                raise ErrorTrazado(f"las curvas de V{i} y V{i+1} se solapan {-r:.2f} m; "
                                   "reduzca radios o separe los vertices")
            if r > 1e-4:
                poner(Elemento("recta", float(r), 0, 0, th=float(az[i])))
            c = cur.get(i + 1)
            if c:
                k, th, n = c["sg"] / c["R"], float(az[i]), i + 1
                if c["L1"] > 0:
                    poner(Elemento("clotoide", c["L1"], 0, k, V[n]["A1"], n, th=th))
                    th += k * c["L1"] / 2
                if c["Dc"] > 1e-6:
                    poner(Elemento("circular", c["Dc"], k, k, 0, n, th=th))
                    th += k * c["Dc"]
                if c["L2"] > 0:
                    poner(Elemento("clotoide", c["L2"], k, 0, V[n]["A2"], n, th=th))
        self.longitud = pk
        self.cierre = math.hypot(x - P[-1][0], y - P[-1][1])
        if self.cierre > 1e-3:
            raise ErrorTrazado(f"error interno: el eje no cierra ({self.cierre:.4f} m)")

    def en(self, pk, despl=0.0):
        """(x, y, orientacion, curvatura) en un PK; despl + a la derecha."""
        if not -1e-9 <= pk <= self.longitud + 1e-6:
            raise ErrorTrazado(f"PK {pk} fuera del eje")
        e = next((e for e in self.elementos if pk <= e.pk + e.L), self.elementos[-1])
        x, y, th, k = e.en(min(max(pk - e.pk, 0), e.L))
        return x + despl * math.sin(th), y - despl * math.cos(th), th, k

    # -------------------------------------------------------------- consistencia (4.6)
    def ccr(self):
        """Tasa de cambio de curvatura (gon/km) de cada curva y media ponderada del tramo."""
        o = [(c["i"], 63700 * c["D"] / (c["L1"] + c["Dc"] + c["L2"]), c["L1"] + c["Dc"] + c["L2"]) for c in self.curvas]
        return o, sum(a * b for _, a, b in o) / sum(b for *_, b in o) if o else 0.0

    def v85(self, paso=2.0):
        """Velocidad de operacion estimada (km/h): (pk, sentido creciente, sentido decreciente).
        Modelo de Perez-Zuriaga para carreteras convencionales espanolas (Rutas 154, 2013). Radios de 70 a 950 m:
        por debajo se usa 70; por encima se trata como recta."""
        s = np.unique(np.r_[np.arange(0, self.longitud, paso), self.longitud, [e.pk for e in self.elementos]])
        C = []
        for e in self.elementos:
            if e.tipo == "circular" and 1 / abs(e.k0) < 950:
                R = max(70.0, 1 / abs(e.k0))
                C.append((e.pk, e.pk + e.L, R, 102.048 - 3990.26 / R if R <= 400 else 97.4254 - 3310.94 / R))
        o = []
        for sg in (1, -1):
            v = np.full(len(s), 110.0)
            for a, b, R, vc in C:                         # aceleracion al salir y deceleracion al entrar, m/s2
                sal, ent = .41706 + 65.93588 / R, .313 + 114.436 / R
                d0, d1 = (ent, sal) if sg > 0 else (sal, ent)
                d = np.where(s < a, 2 * d0 * (a - s), np.where(s > b, 2 * d1 * (s - b), 0))
                v = np.minimum(v, 3.6 * np.sqrt((vc / 3.6) ** 2 + d))
            bor = [(None, 0.0)] + [(c, None) for c in C] + [(None, self.longitud)]
            for i in range(len(bor) - 1):                 # velocidad que se alcanza en la recta segun su longitud
                a, b = bor[i][0], bor[i + 1][0]
                p, q = a[1] if a else 0.0, b[0] if b else self.longitud
                ant = (a if sg > 0 else b) or (b if sg > 0 else a)
                if ant:
                    L = sum(max(0, min(q, e.pk + e.L) - max(p, e.pk)) for e in self.elementos if e.tipo != "clotoide")
                    vt = ant[3] + (1 - math.exp(-(.00135 + (ant[2] - 100) * 7.00625e-6) * L)) * (110 - ant[3])
                    m = (s > p) & (s < q); v[m] = np.minimum(v[m], max(vt, ant[3]))
            o.append(v)
        return s, o[0], o[1]

    def consistencia(self):
        """[(elemento, PK inicial, PK final, V85 maxima creciente, V85 maxima decreciente, admite 30 km/h)]"""
        s, u, w = self.v85(); o = []
        for e in self.elementos:
            if e.tipo == "clotoide":
                continue
            m = (s >= e.pk + min(.5, e.L / 4)) & (s <= e.pk + e.L - min(.5, e.L / 4))
            if not m.any():
                m = np.zeros(len(s), bool); m[np.argmin(abs(s - e.pk - e.L / 2))] = True
            amplio = e.L > RECTA_LIMITADA[self.vp] if e.tipo == "recta" else 1 / abs(e.k0) >= 2 * RMIN[self.vp]
            o.append((f"V{e.vertice}" if e.tipo == "circular" else "recta", e.pk, e.pk + e.L, float(u[m].max()), float(w[m].max()), amplio))
        return o

    def comprobar_consistencia(self):
        o = []
        if self.curvas:
            C, S = self.ccr(); i, v, _ = max(C, key=lambda q: abs(q[1] - S)); d = abs(v - S)
            o.append(("CUMPLE" if d <= 360 else "AVISO", "consistencia", f"{'buena' if d <= 180 else 'aceptable' if d <= 360 else 'no aceptable'} por curvatura: la curva V{i} se aparta {d:.0f} gon/km de la media (buena hasta 180, aceptable hasta 360)"))
        if self.vp >= 100 or not self.curvas:
            return o
        E = self.consistencia(); g = lambda q: 0 if q[0] <= 10 else 1 if q[0] <= 20 or (q[0] <= 30 and q[1]) else 2; nom = ("buena", "aceptable", "no aceptable")
        L = [(max(e[3], e[4]) - self.vp, e[5], e) for e in E]; m = max(L, key=lambda q: (g(q), q[0])); n = g(m)
        o.append(("CUMPLE" if n < 2 else "AVISO", "consistencia", f"{nom[n]} frente a Vp: V85 estimada de {m[0] + self.vp:.0f} km/h en {m[2][0]} PK {fpk(m[2][1])}, {m[0]:+.0f} sobre la de proyecto"))
        if len(E) > 1:
            d, a, b = max(((max(abs(p[k] - q[k]) for k in (3, 4)), p, q) for p, q in zip(E, E[1:])), key=lambda q: q[0]); n = 0 if d <= 10 else 1 if d <= 20 else 2
            o.append(("CUMPLE" if n < 2 else "AVISO", "consistencia", f"{nom[n]} entre elementos seguidos: {d:.0f} km/h de {a[0]} PK {fpk(a[1])} a {b[0]} PK {fpk(b[1])} (buena hasta 10, aceptable hasta 20)"))
        return o

    # -------------------------------------------------------------- comprobacion
    def comprobar(self):
        """Lista de (estado, donde, texto)."""
        o, vp = [], self.vp
        add = lambda ok, donde, txt, mal="INCUMPLE": o.append(("CUMPLE" if ok else mal, donde, txt))
        for c in self.curvas:
            w, R = f"V{c['i']}", c["R"]
            add(R >= RMIN[vp], w, f"radio {R:.0f} m, minimo {RMIN[vp]} m para Vp {vp} km/h")
            if c["omega"] < 6:
                add(c["omega"] >= 2, w, f"angulo entre rectas {c['omega']:.2f} gon; conviene que no baje de 2", "AVISO")
                n = 325 - 25 * c["omega"]
                add(c["L1"] == c["L2"] == 0, w, "angulo menor de 6 gon: curva circular sin clotoides")
                add(c["Dc"] >= n, w, f"desarrollo circular {c['Dc']:.1f} m, minimo {n:.1f} m")
                continue
            add(c["omega"] >= 20, w, f"giro total {c['omega']:.1f} gon; en general 20 o mas, se aceptan 6 a 20", "AVISO")
            for nom, L in (("entrada", c["L1"]), ("salida", c["L2"])):
                if L == 0:
                    add(R >= r_sin_clotoide(vp), w, f"sin clotoide de {nom}; solo se admite con R >= {r_sin_clotoide(vp):.0f} m")
                    continue
                crit = max(c["minimas"], key=c["minimas"].get)
                add(L >= c["Lmin"] - 1e-6, w,
                    f"clotoide de {nom} L = {L:.1f} m, minimo {c['Lmin']:.1f} m (manda: {crit})")
                add(L <= 1.5 * c["Lmin"] + 1e-6, w,
                    f"clotoide de {nom} L = {L:.1f} m, maximo {1.5*c['Lmin']:.1f} m")
            if c["L1"] != c["L2"]:
                add(False, w, "clotoides asimetricas; conviene que sean simetricas", "AVISO")
            rec = math.pi * c["omega"] * R / 500
            if 0 < min(c["L1"], c["L2"]) < rec - 1e-6:
                add(False, w, f"cada clotoide deberia girar 1/5 del total: L = {rec:.0f} m recomendada (maximo {1.5*c['Lmin']:.0f})", "AVISO")
        for n, e in enumerate(self.elementos):
            if e.tipo != "recta":
                continue
            w = f"recta PK {fpk(e.pk)}"
            add(e.L <= 16.7 * vp, w, f"longitud {e.L:.1f} m, maximo recomendado {16.7*vp:.0f} m", "AVISO")
            a = next((c for c in reversed(self.curvas) if n > 0 and c["i"] == self.elementos[n-1].vertice), None)
            b = next((c for c in self.curvas if n + 1 < len(self.elementos)
                      and c["i"] == self.elementos[n+1].vertice), None)
            if a and b:
                s = a["sg"] != b["sg"]
                m = (1.39 if s else 2.78) * vp
                add(e.L >= m, w, f"longitud {e.L:.1f} m, minimo recomendado {m:.0f} m "
                                 f"(curvas de {'distinto' if s else 'igual'} sentido)", "AVISO")
        fin = {c["i"]: max(e.pk + e.L for e in self.elementos if e.vertice == c["i"]) for c in self.curvas}
        ini = {c["i"]: min(e.pk for e in self.elementos if e.vertice == c["i"]) for c in self.curvas}
        for a, b in zip(self.curvas, self.curvas[1:]):          # 4.5, en los dos sentidos de marcha
            L = ini[b["i"]] - fin[a["i"]]
            if L <= RECTA_LIMITADA[vp]:
                for p, q in ((a, b), (b, a)):
                    m, M = relacion_radios(p["R"])
                    add(m <= q["R"] < M, f"V{p['i']} a V{q['i']}", f"radio {q['R']:.0f} m tras uno de {p['R']:.0f} con recta de {L:.0f} m: "
                        f"entre {m:.0f} y {'sin limite' if M == math.inf else f'{M:.0f}'} (tabla 4.7)")
            else:
                m = 700 if grupo(vp) == 2 else 2 * RMIN[vp]
                for p, q in ((a, b), (b, a)):
                    add(q["R"] >= m, f"V{p['i']} a V{q['i']}", f"radio {q['R']:.0f} m tras recta de {L:.0f} m (mas de {RECTA_LIMITADA[vp]}): minimo {m} m (4.5)")
        return o + self.comprobar_consistencia()


def fpk(pk):
    k = int((pk + 5e-4) // 1000)
    return f"{k}+{pk - 1000*k:07.3f}"


# ------------------------------------------------------------------ Textos
TILDES = {"minimo": "mínimo", "minima": "mínima", "minimos": "mínimos", "maximo": "máximo", "maxima": "máxima", "inclinacion": "inclinación", "concavo": "cóncavo", "arcen": "arcén",
          "deberia": "debería", "deberian": "deberían", "estan": "están", "aceleracion": "aceleración", "centrifuga": "centrífuga", "percepcion": "percepción", "transicion": "transición",
          "angulo": "ángulo", "mas": "más", "asimetricas": "asimétricas", "desague": "desagüe", "linea": "línea",  "simetricas": "simétricas", "cubicacion": "cubicación", "justificacion": "justificación", "limite": "límite", "vertices": "vértices"}


def tl(s):
    s = re.sub(r"[A-Za-z]+", lambda m: TILDES.get(m[0], m[0]), s)
    s = re.sub(r"(\d\+\d{3})\.(\d{3})", lambda m: m[1] + ("" if m[2] == "000" else "," + m[2]), s)
    return re.sub(r"(?<![\d.(])(?<!tabla )(\d+)\.(\d+)(?![\d.)])", r"\1,\2", s)


# ------------------------------------------------------------------ Entrada / salida
def leer(ruta, radio=None):
    if ruta.lower().endswith((".geojson", ".json")):
        with open(ruta, encoding="utf-8") as f:
            g = json.load(f)
        geos = [x["geometry"] for x in g["features"]] if g.get("type") == "FeatureCollection" \
            else [g.get("geometry", g)]
        if len(geos) != 1:
            raise ErrorTrazado(f"el GeoJSON tiene {len(geos)} entidades; debe tener una sola linea")
        co = geos[0]["coordinates"]
        if geos[0]["type"] == "MultiLineString":
            if len(co) != 1:
                raise ErrorTrazado("la linea tiene varias partes; unalas en QGIS")
            co = co[0]
        elif geos[0]["type"] != "LineString":
            raise ErrorTrazado("la entidad debe ser una linea")
        if all(abs(c[0]) <= 180 and abs(c[1]) <= 90 for c in co):
            raise ErrorTrazado("coordenadas en grados; exporte en UTM (en Canarias, EPSG:4083)")
        if not radio:
            raise ErrorTrazado("con GeoJSON indique --radio")
        return [dict(x=c[0], y=c[1], R=radio, A1=None, A2=None) for c in co]
    num = lambda s: float(s) if s and s.strip() else None
    with open(ruta, newline="", encoding="utf-8-sig") as f:
        return [dict(x=float(r["x"]), y=float(r["y"]), R=num(r.get("R")) or radio,
                     A1=num(r.get("A1")), A2=num(r.get("A2"))) for r in csv.DictReader(f)]


def exportar(eje, carpeta, paso=20.0, epsg=4083):
    import ezdxf
    from ezdxf.enums import TextEntityAlignment as TA
    os.makedirs(carpeta, exist_ok=True)
    r = lambda n: os.path.join(carpeta, n)

    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.M
    ms = doc.modelspace()
    for n, c in (("EJE_RECTA", 5), ("EJE_CLOTOIDE", 3), ("EJE_CIRCULAR", 1),
                 ("VERTICES", 8), ("PK", 7), ("SINGULARES", 6)):
        doc.layers.add(n, color=c)
    ms.add_lwpolyline([(v["x"], v["y"]) for v in eje.v],
                      dxfattribs={"layer": "VERTICES", "linetype": "DASHED"})
    linea = []
    for e in eje.elementos:
        x1, y1, th1, _ = e.en(e.L)
        n = 1 if e.tipo == "recta" else max(2, math.ceil(e.L / 1.0))
        pts = [e.en(e.L * j / n)[:2] for j in range(n + 1)]
        linea += pts if not linea else pts[1:]
        if e.tipo == "recta":
            ms.add_line((e.x, e.y), (x1, y1), dxfattribs={"layer": "EJE_RECTA"})
        elif e.tipo == "clotoide":
            ms.add_lwpolyline(pts, dxfattribs={"layer": "EJE_CLOTOIDE"})
        else:
            R = 1 / e.k0                       # con signo
            cx, cy = e.x - R * math.sin(e.th), e.y + R * math.cos(e.th)
            a = math.degrees(math.atan2(e.y - cy, e.x - cx))
            b = math.degrees(math.atan2(y1 - cy, x1 - cx))
            if R < 0:
                a, b = b, a
            ms.add_arc((cx, cy), abs(R), a, b, dxfattribs={"layer": "EJE_CIRCULAR"})

    def rotulo(pk, texto, capa, lado, largo, alto):
        x0, y0, th, _ = eje.en(pk)
        x1, y1, _, _ = eje.en(pk, lado * largo)
        ms.add_line((x0, y0), (x1, y1), dxfattribs={"layer": capa})
        if texto:
            x2, y2, _, _ = eje.en(pk, lado * (largo + 1))
            g = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 360
            inv = 90 < g < 270
            ms.add_text(texto, height=alto, rotation=g - 180 if inv else g,
                        dxfattribs={"layer": capa}).set_placement(
                (x2, y2), align=TA.MIDDLE_RIGHT if inv else TA.MIDDLE_LEFT)

    pks = [j * paso for j in range(int((eje.longitud - 1e-6) // paso) + 1)]
    for pk in pks:
        cien = abs(pk / 100 - round(pk / 100)) < 1e-9
        rotulo(pk, fpk(pk)[:-4] if cien else "", "PK", 1, 5 if cien else 2, 3)
    ab = {"recta": "R", "clotoide": "CL", "circular": "C"}
    for a, b in zip(eje.elementos, eje.elementos[1:]):
        rotulo(b.pk, f"{ab[a.tipo]}-{ab[b.tipo]} {fpk(b.pk)}", "SINGULARES", -1, 8, 2.5)
    doc.saveas(r("planta.dxf"))

    with open(r("eje.geojson"), "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection",
                   "crs": {"type": "name", "properties": {"name": f"urn:ogc:def:crs:EPSG::{epsg}"}},
                   "features": [{"type": "Feature",
                                 "properties": {"vp": eje.vp, "longitud": round(eje.longitud, 3)},
                                 "geometry": {"type": "LineString",
                                              "coordinates": [[round(a, 4), round(b, 4)] for a, b in linea]}}]}, f)

    def tabla(nombre, cab, filas):
        with open(r(nombre), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cab)
            w.writerows(filas)

    q = lambda v: "" if v is None else f"{v:g}"
    tabla("vertices.csv", ["x", "y", "R", "A1", "A2"],
          [[f"{v['x']:.3f}", f"{v['y']:.3f}"] + ([q(v.get(c)) for c in ("R", "A1", "A2")]
           if 0 < i < len(eje.v) - 1 else ["", "", ""]) for i, v in enumerate(eje.v)])
    filas = []
    for e in eje.elementos:
        k = e.k0 or e.k1
        filas.append([e.tipo, fpk(e.pk), f"{e.L:.3f}", f"{e.x:.3f}", f"{e.y:.3f}",
                      f"{azimut_gon(e.th):.4f}", f"{-1/k:.3f}" if k else "infinito", q(e.A) if e.A else ""])
    x, y, th, _ = eje.en(eje.longitud)
    filas.append(["fin", fpk(eje.longitud), "", f"{x:.3f}", f"{y:.3f}", f"{azimut_gon(th):.4f}", "", ""])
    tabla("alineaciones.csv", ["tipo", "pk", "longitud", "x", "y", "azimut_gon",
                               "radio (+ derecha, - izquierda)", "A"], filas)
    filas = []
    for pk in pks + [eje.longitud]:
        x, y, th, k = eje.en(pk)
        filas.append([fpk(pk), f"{x:.3f}", f"{y:.3f}", f"{azimut_gon(th):.4f}",
                      f"{-1/k:.2f}" if abs(k) > 1e-9 else "infinito"])
    tabla("replanteo.csv", ["pk", "x", "y", "azimut_gon", "radio"], filas)

    res = eje.comprobar()
    with open(r("comprobacion.md"), "w", encoding="utf-8") as f:
        f.write(f"# Comprobacion del trazado en planta (3.1-IC)\n\nCarretera C-{eje.vp}, grupo {grupo(eje.vp)}. "
                f"Longitud {eje.longitud:.3f} m. Carril {eje.carril:g} m.\n\n"
                "| Estado | Elemento | Comprobacion |\n|---|---|---|\n")
        for s, w, t in res:
            f.write(f"| {s} | {w} | {t} |\n")
        f.write("\n## Curvas\n\n| Vertice | R (m) | Peralte (%) | Ve (km/h) | Giro (gon) | L1 | Circular | L2 |\n"
                "|---|---|---|---|---|---|---|---|\n")
        for c in eje.curvas:
            f.write(f"| V{c['i']} | {c['R']:.0f} | {c['p']:.2f} | {c['ve']:.1f} | {c['omega']:.2f} | "
                    f"{c['L1']:.2f} | {c['Dc']:.2f} | {c['L2']:.2f} |\n")
        f.write("\n## Sin comprobar todavia\n\n- Visibilidad de parada: la calcula trazado_secciones.py\n- Recta de longitud ilimitada antes de la primera curva\n- Autopistas, autovias y carreteras multicarril\n")
    return res


def main():
    p = argparse.ArgumentParser(description="Trazado en planta con comprobacion de la 3.1-IC")
    p.add_argument("entrada")
    p.add_argument("--vp", type=int, default=60, help="velocidad de proyecto: 40 a 100 km/h")
    p.add_argument("--radio", type=float, help="radio por defecto")
    p.add_argument("--carril", type=float, default=3.5, help="ancho de carril (m)")
    p.add_argument("--paso", type=float, default=20)
    p.add_argument("--epsg", type=int, default=4083, help="4083 = REGCAN95 UTM 28N")
    p.add_argument("--salida", default="salida")
    a = p.parse_args()
    try:
        eje = Eje(leer(a.entrada, a.radio), a.vp, a.carril)
        res = exportar(eje, a.salida, a.paso, a.epsg)
    except ErrorTrazado as e:
        sys.exit(f"No se puede trazar: {e}")
    print(f"Longitud {eje.longitud:.3f} m, {len(eje.curvas)} curvas")
    for s, w, t in res:
        print(f"  {s:9}{w}: {t}")
    print(f"Archivos en {a.salida}/")


if __name__ == "__main__":
    main()
