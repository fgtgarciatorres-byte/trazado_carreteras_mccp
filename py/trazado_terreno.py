#!/usr/bin/env python3
"""
trazado_terreno.py - Convierte cartografia 3D (curvas de nivel y puntos acotados) en un MDT .asc
para trazado_alzado.py y trazado_secciones.py.

Lee DGN de MicroStation V7 y DXF. Un DWG hay que guardarlo antes como DXF.
Instalar una vez:  pip install scipy ezdxf   (el DGN se lee con trazado_dgn.py)

USO
  python trazado_terreno.py plano.dgn --listar
  python trazado_terreno.py plano.dgn --capas 4,5 --puntos 7,8 --malla 2 --salida mdt.asc

  --capas    curvas de nivel u otras lineas con cota (nivel en DGN, nombre de capa en DXF)
  --puntos   puntos acotados; si son circulitos, se toma su centro
  --lejos    metros al dato mas cercano a partir de los cuales no se inventa terreno
"""
import argparse, os, sys, warnings
import numpy as np
from trazado_planta import ErrorTrazado
from trazado_alzado import Terreno, guardar_asc


def leer_cad(ruta):
    """[(capa, tipo, Nx3)]"""
    warnings.filterwarnings("ignore")
    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".dwg":
        raise ErrorTrazado("guarde el DWG como DXF desde su programa de CAD")
    out = []
    if ext == ".dgn":
        import trazado_dgn
        out = trazado_dgn.leer(ruta)
    else:
        import ezdxf
        for e in ezdxf.readfile(ruta).modelspace():
            k = e.dxftype(); c = None
            if k == "LWPOLYLINE":
                c = [(p[0], p[1], e.dxf.elevation) for p in e.get_points()]
            elif k == "POLYLINE":
                c = [(v.dxf.location.x, v.dxf.location.y, v.dxf.location.z if e.is_3d_polyline else e.dxf.elevation.z) for v in e.vertices]
            elif k == "LINE":
                c = [tuple(e.dxf.start), tuple(e.dxf.end)]
            elif k == "SPLINE":
                c = [tuple(p) for p in e.flattening(.1)]
            elif k == "POINT":
                c = [tuple(e.dxf.location)]
            elif k in ("INSERT", "TEXT"):
                c = [tuple(e.dxf.insert)]
            if c:
                out.append((e.dxf.layer, k, np.array(c, float)))
    return out


def ordenar(cad, capas, puntos):
    lin = [c for k, _, c in cad if k in capas and len(c) > 1]
    pun = np.array([c.mean(0) if len(c) == 1 else (*((c.min(0) + c.max(0)) / 2)[:2], c[:, 2].mean()) for k, _, c in cad if k in puntos]).reshape(-1, 3)
    return lin, pun


def densificar(c, d):
    r = [c[:1]]
    for a, b in zip(c, c[1:]):
        n = max(1, int(np.ceil(np.hypot(*(b - a)[:2]) / d)))
        r.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
    return np.vstack(r)


def malla(lin, pun, h=2.0, lejos=60.0, nombre=""):
    from scipy.interpolate import LinearNDInterpolator
    from scipy.spatial import cKDTree
    D = np.vstack([densificar(c, max(h, 5)) for c in lin] + ([pun] if len(pun) else []))
    D = D[np.isfinite(D).all(1)]
    med = np.median(D[:, :2], 0); D = D[(abs(D[:, :2] - med) < 1e5).all(1)]      # elementos perdidos
    if not len(D) or np.ptp(D[:, 2]) < .1:
        raise ErrorTrazado("esas capas no tienen cota: las curvas estan dibujadas en plano")
    _, i = np.unique(np.round(D[:, :2], 2), axis=0, return_index=True); D = D[i]
    o = D[:, :2].min(0)
    x = np.arange(np.floor(o[0] / h) * h, D[:, 0].max() + h, h); y = np.arange(np.floor(o[1] / h) * h, D[:, 1].max() + h, h)
    X, Y = np.meshgrid(x, y); Q = np.c_[X.ravel(), Y.ravel()] - o
    Z = LinearNDInterpolator(D[:, :2] - o, D[:, 2])(Q)
    Z[cKDTree(D[:, :2] - o).query(Q)[0] > lejos] = np.nan
    return Terreno(x, y, Z.reshape(X.shape), nombre)


def contraste(lin, pun, h, lejos):
    """Error del terreno hecho SOLO con las curvas, medido en los puntos acotados."""
    t = malla(lin, np.empty((0, 3)), h, lejos); e = []
    for p in pun:
        try:
            e.append(float(t.z(p[0], p[1])) - p[2])
        except ErrorTrazado:
            pass
    return np.array(e)


def main():
    p = argparse.ArgumentParser(description="De curvas de nivel a MDT")
    p.add_argument("plano"); p.add_argument("--listar", action="store_true")
    p.add_argument("--capas", default=""); p.add_argument("--puntos", default="")
    p.add_argument("--malla", type=float, default=2); p.add_argument("--lejos", type=float, default=60)
    p.add_argument("--salida", default="mdt.asc")
    a = p.parse_args()
    try:
        cad = leer_cad(a.plano)
        if a.listar or not a.capas:
            print(f"{'capa':28}{'elementos':>10}{'vertices':>10}{'cota min':>10}{'cota max':>10}  a cota constante")
            for k in sorted({c[0] for c in cad}, key=lambda s: (len(s), s)):
                q = [c[2] for c in cad if c[0] == k]; z = np.concatenate([c[:, 2] for c in q])
                cte = np.mean([np.ptp(c[:, 2]) < 1e-3 for c in q])
                print(f"{k:28}{len(q):10}{len(z):10}{np.nanmin(z):10.2f}{np.nanmax(z):10.2f}  {cte*100:.0f} %")
            return
        s = lambda t: {q.strip() for q in t.split(",") if q.strip()}
        lin, pun = ordenar(cad, s(a.capas), s(a.puntos))
        if not lin:
            raise ErrorTrazado("no hay lineas en esas capas; use --listar")
        t = malla(lin, pun, a.malla, a.lejos); guardar(t, a.salida)
        print(f"MDT de {len(t.x)} x {len(t.y)} celdas de {a.malla:g} m, cotas {np.nanmin(t.Z):.1f} a {np.nanmax(t.Z):.1f}, {np.isfinite(t.Z).mean()*100:.0f} % con dato")
        if len(pun):
            e = contraste(lin, pun, a.malla, a.lejos)
            print(f"Contraste de las curvas con {len(e)} puntos acotados: error medio {e.mean():+.2f} m, tipico {np.sqrt((e**2).mean()):.2f} m, maximo {abs(e).max():.2f} m")
    except ErrorTrazado as e:
        sys.exit(f"No se puede hacer el terreno: {e}")


def guardar(t, ruta):
    guardar_asc(Terreno(t.x, t.y, np.where(np.isnan(t.Z), -9999, t.Z), ""), ruta)


if __name__ == "__main__":
    main()
