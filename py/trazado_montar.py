"""trazado_montar.py - Reune eje, rasante, terreno y seccion en el diccionario que usan planos y anejos."""
import numpy as np
import trazado_secciones as TS


def montar(eje, ter, ras, vp, datos, paso=20.0, vis=None):
    """Igual que calcular, con los objetos ya creados."""
    t = TS.Tipo(**{"berma": TS.TABLA_7_1[vp][4], "ancho": 60.0, **datos.get("seccion", {})}); eje.carril = t.carril
    S, V = TS.cubicar(eje, ras, ter, t, paso)
    f = np.unique(np.r_[np.arange(0, eje.longitud, 5.), eje.longitud, [s["pk"] for s in S]])
    xy = np.array([eje.en(a)[:2] for a in f]); W = TS.Vista(eje, ras, ter, t)
    return dict(eje=eje, ter=ter, ras=ras, t=t, S=S, V=V, f=f, xy=xy, zt=ter.z(*xy.T), zr=ras.z(f), vis=TS.visibilidad(eje, ras, ter, t, vista=W) if vis is None else vis,
                adel=TS.adelantamiento(eje, W),
                vp=vp, paso=paso, cp=datos.get("coef_paso", 1.0), datos=datos)
