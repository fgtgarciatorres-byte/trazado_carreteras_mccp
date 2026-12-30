"""web.py - Puente entre la pagina y los modulos trazado_*. Cada funcion recibe y devuelve JSON."""
import json, math, os, shutil, zipfile
import numpy as np
import trazado_planta as TP
import trazado_alzado as TA
import trazado_secciones as TS
import trazado_terreno as TT
from trazado_planta import ErrorTrazado, fpk, tl

G = {}


def _r(v, d=3):
    return [None if not math.isfinite(x) else round(float(x), d) for x in np.ravel(v)]


def _chk(C):
    return [[a, tl(b), tl(c)] for a, b, c in C]


def _info(t):
    import contourpy
    G.clear(); G["ter"] = t
    n = max(1, math.ceil(max(t.Z.shape) / 420)); X, Y, Z = t.x[::n], t.y[::n], t.Z[::n, ::n]
    if not np.isfinite(Z).any():
        raise ErrorTrazado("el terreno no tiene datos")
    lo, hi = float(np.nanmin(t.Z)), float(np.nanmax(t.Z))
    eq = next((e for e in (.5, 1, 2, 5, 10, 20, 25, 50, 100) if (hi - lo) / e <= 45), 200)
    cg = contourpy.contour_generator(X, Y, np.ma.masked_invalid(Z)); C = []
    for z in np.arange(math.ceil(lo / eq) * eq, hi, eq):
        L = [_r(c, 1) for c in cg.lines(z) if len(c) > 4]
        if L:
            C.append([round(float(z), 2), L])
    return dict(nombre=t.nombre, eq=eq, curvas=C, zmin=lo, zmax=hi, malla=float(t.x[1] - t.x[0]), sintetico="SINTETICO" in t.nombre,
                rej=dict(x0=float(X[0]), y0=float(Y[0]), dx=float(X[1] - X[0]), nx=len(X), ny=len(Y), z=_r(Z, 1)))


def terreno_ejemplo(a):
    eje = TP.Eje(TP.leer("ejemplo_vertices.csv"), 60)
    return dict(_info(TA.terreno_prueba(eje, 7)), vertices=eje_v("ejemplo_vertices.csv"))


def eje_v(ruta):
    return [{k: v.get(k) for k in ("x", "y", "R", "A1", "A2")} for v in TP.leer(ruta)]


def capas(a):
    cad = TT.leer_cad(a["ruta"]); G["cad"] = cad; o = []
    for k in sorted({c[0] for c in cad}, key=lambda s: (len(s), s)):
        q = [c for c in cad if c[0] == k]; z = np.concatenate([c[2][:, 2] for c in q]); z = z[np.isfinite(z)]
        if not len(z):
            continue
        cte = float(np.mean([np.ptp(c[2][:, 2]) < 1e-3 for c in q])); lin = [c for c in q if len(c[2]) > 1]; nv = sum(len(c[2]) for c in lin); r = float(np.ptp(z))
        o.append(dict(capa=k, n=len(q), nv=int(len(z)), z0=float(z.min()), z1=float(z.max()), curva=bool(cte > .98 and nv > 400 and nv / len(lin) > 12 and r > 4),
                      punto=bool(len(q) > 40 and r > 4 and np.mean([c[1] in ("ELLIPSE", "POINT", "INSERT") for c in q]) > .9)))
    return o


def terreno(a):
    r = a["ruta"]; nota = ""; m = a.get("raster")
    if m:                                                 # GeoTIFF ya descodificado por el navegador
        Z = np.fromfile(r, "<f4").astype(float).reshape(m["alto"], m["ancho"]); h, k = m["dx"], m["dy"]
        if m["sin"] is not None:
            Z[np.isclose(Z, m["sin"], rtol=1e-6)] = np.nan
        Z[~np.isfinite(Z) | (abs(Z) > 1e5)] = np.nan
        t = TA.Terreno(m["x"] + h * np.arange(m["ancho"]), m["y"] - k * np.arange(m["alto"])[::-1], Z[::-1], os.path.basename(a["rotulo"]))
        return dict(_info(t), nota=nota)
    if r.lower().endswith((".dgn", ".dxf")):
        cad = G.get("cad") or TT.leer_cad(r); lin, pun = TT.ordenar(cad, set(a["capas"]), set(a["puntos"]))
        if not lin:
            raise ErrorTrazado("marque al menos una capa con curvas de nivel")
        ext = np.ptp(np.vstack(lin)[:, :2], axis=0); h = a["malla"]
        if ext[0] * ext[1] / h / h > 6e6:
            raise ErrorTrazado(f"la zona es muy grande para una malla de {h:g} m; use una malla mayor")
        t = TT.malla(lin, pun, h, a["lejos"], os.path.basename(r))
        if len(pun):
            e = TT.contraste(lin, pun, h, a["lejos"])
            if len(e):
                nota = "Curvas contrastadas con %d puntos acotados: diferencia típica %s m, máxima %s m." % (len(e), f"{np.sqrt((e**2).mean()):.2f}".replace(".", ","), f"{abs(e).max():.2f}".replace(".", ","))
    else:
        t = TA.leer_mdt(r)
    return dict(_info(t), nota=nota)


def planta(a):
    V = [dict(x=float(v["x"]), y=float(v["y"]), R=v.get("R"), A1=v.get("A1"), A2=v.get("A2")) for v in a["vertices"]]
    eje = TP.Eje(V, int(a["vp"]), float(a["carril"])); G["eje"] = eje
    f = np.unique(np.r_[np.arange(0, eje.longitud, 5.), [e.pk for e in eje.elementos], eje.longitud]); P = np.array([eje.en(s)[:2] for s in f])
    o = dict(longitud=eje.longitud, f=_r(f), x=_r(P[:, 0]), y=_r(P[:, 1]), chk=_chk(eje.comprobar()),
             A=[[v.get("A1"), v.get("A2")] for v in eje.v], elementos=[dict(tipo=e.tipo, pk=e.pk, L=e.L, R=1 / (e.k0 or e.k1) * -1 if e.tipo != "recta" else None, A=e.A) for e in eje.elementos],
             marcas=[[float(s), *map(float, eje.en(s)[:2]), float(eje.en(s)[2])] for s in np.arange(0, eje.longitud, 100)])
    try:
        o["zt"] = _r(G["ter"].z(P[:, 0], P[:, 1]))
    except ErrorTrazado as e:
        o["zt"] = None; o["aviso"] = str(e)
    G["f"] = f
    return o


def _terreno_eje(paso=10.0):
    e = G["eje"]; s = np.linspace(0, e.longitud, max(40, int(e.longitud / paso))); q = np.array([e.en(t)[:2] for t in s])
    return s, G["ter"].z(q[:, 0], q[:, 1])


def proponer(a):
    s, z = _terreno_eje(); e = G["eje"]; r = TA.proponer(s, z, e.vp, eje=e)
    return [dict(pk=float(p), z=round(float(v), 3), Kv=k) for p, v, k in zip(r.pk, r.zv, [None, *(float(a["K"]) for a in r.ac), None])]


def alzado(a):
    e = G["eje"]; r = TA.Rasante([(float(v["pk"]), float(v["z"]), v.get("Kv")) for v in a["rasante"]], e.vp); G["ras"] = r
    return dict(z=_r(r.z(G["f"])), i=_r(r.i, 6), chk=_chk(r.comprobar(e)), ac=[dict(n=int(q["n"]), pk=q["pk"], K=q["K"], L=q["L"], tipo=tl(q["tipo"])) for q in r.ac])


def _datos(a):
    b = {k: float(v) for k, v in a["tipo"].items() if v is not None}
    return {**a.get("datos", {}), "seccion": {**b, "ancho": 60.0}, "coef_paso": float(a.get("cp") or 1)}


def secciones(a):
    import trazado_montar as PC
    e, r, t = G["eje"], G["ras"], G["ter"]
    if abs(r.pk[-1] - e.longitud) > .01:
        raise ErrorTrazado("la rasante no llega al final del eje; revise el paso Alzado")
    D = PC.montar(e, t, r, e.vp, _datos(a), float(a["paso"])); G["D"] = D; S, V, cp = D["S"], D["V"], D["cp"]; o = []
    for s in S:
        q = (s["of"] >= s["pol"][0][0] - 8) & (s["of"] <= s["pol"][-1][0] + 8)
        o.append(dict(pk=s["pk"], rot=tl(fpk(s["pk"])), pol=[_r(p, 3) for p in s["pol"]], o=_r(s["of"][q][::2], 2), z=_r(s["zt"][q][::2], 3), D=s["D"], T=s["T"], m=s["ad"] * cp - s["at"], zr=s["zr"],
                      zt=float(np.interp(0, s["of"], s["zt"])), pie=[[*map(float, TS.mundo(s, s["pol"][i][0]))] for i in (0, -1)]))
    vis = [["INCUMPLE", f"PK {tl(fpk(x))} a {tl(fpk(y))}, sentido {'creciente' if g > 0 else 'decreciente'}", f"visibilidad de parada: {d:.0f} m de {n:.0f} necesarios"] for x, y, g, d, n in TS.tramos_sin_visibilidad(D["vis"])]
    sec = _chk([(x, "sección", y) for x, y in TS.comprobar_seccion(e, D["t"], ras=r)])
    if not vis:
        vis = [["CUMPLE", "eje comprobado", "visibilidad de parada a la velocidad de proyecto en los dos sentidos"]]
    fin = TS.sin_eje(D["vis"])
    if any(fin.values()):
        vis.append(["AVISO", "extremos", f"visibilidad de parada sin comprobar en los últimos {fin[1]:.0f} m del sentido creciente y {fin[-1]:.0f} m del decreciente: falta eje más allá"])
    T = TS.tramos_vis85(D["vis"])
    if T:
        x, y, g, d, n = max(T, key=lambda q: q[4] - q[3]); vis.append(["AVISO", "visibilidad a V85", f"insuficiente en {len(T)} tramos para la V85 estimada; el peor, PK {tl(fpk(x))} a {tl(fpk(y))} en sentido {'creciente' if g > 0 else 'decreciente'}: {d:.0f} m de {n:.0f}"])
    ad = D["adel"]; pc = [round(100 * ad[g][1]) for g in (1, -1)]
    vis.append(["CUMPLE" if min(pc) else "AVISO", "adelantamiento", f"se puede adelantar en el {pc[0]} % del eje en sentido creciente y en el {pc[1]} % en el decreciente (tablas 3.2 y 3.3)"])
    return dict(S=o, D=V["D"], T=V["T"], Dc=V["Dc"], Tc=V["Tc"], V=V["V"], adel=pc, neto=V["D"] * cp - V["T"], chk=vis + sec)


def drenaje(a):
    """Terreno completo y secciones calculadas, para la mesa de drenaje."""
    import base64
    D = G.get("D")
    if D is None:
        raise ErrorTrazado("calcule antes las secciones en el paso Tierras")
    e, t, c = D["ter"], D["t"], 1; dx, dy = float(e.x[1] - e.x[0]), float(e.y[1] - e.y[0])
    if abs(dx - dy) > 1e-3 * dx:
        raise ErrorTrazado("el drenaje necesita una malla de terreno cuadrada; remuestree el modelo en QGIS")
    while e.Z[::c, ::c].size > 1.2e6:
        c += 1
    Z = e.Z[::c, ::c]; S = []
    for s in D["S"]:
        x, y, th, _ = D["eje"].en(s["pk"]); S.append([*_r([s["pk"], x, y, th, s["zr"]], 5), [_r(p, 3) for p in s["pol"]], round(float(s["b"]), 3), t.arcen])
    return dict(nombre=e.nombre, cuneta=t.cuneta, sec=S, ter=dict(x0=float(e.x[0]), y0=float(e.y[0]), dx=dx * c, nx=Z.shape[1], ny=Z.shape[0], f32=base64.b64encode(np.ascontiguousarray(Z, "<f4").tobytes()).decode()))


def documentos(a):
    import ezdxf
    from ezdxf.fonts import fonts
    if not G.get("fuentes"):
        fonts.font_manager.build([os.getcwd() + "/fuentes"], support_dirs=False); G["fuentes"] = True
    import trazado_planos as PL, trazado_anejos as AN
    D = G.get("D")
    if D is None:
        raise ErrorTrazado("calcule antes las secciones en el paso Tierras")
    D["datos"].update({k: v for k, v in a["datos"].items() if v not in (None, "")}); c = "/tmp/doc"; shutil.rmtree(c, ignore_errors=True)
    parte = a["parte"]; D["dren"] = a.get("dren")
    if parte == "planos":
        PL.generar(D, c)
    elif parte == "anejos":
        os.makedirs(c, exist_ok=True); AN.generar(D, c)
    else:
        TS.exportar(D["eje"], D["ras"], D["ter"], D["t"], D["S"], D["V"], c, D["cp"], D["vis"], TS.comprobar_seccion(D["eje"], D["t"], ras=D["ras"]))
        TA.exportar(D["eje"], D["ter"], D["ras"], c); TP.exportar(D["eje"], c)
        for f in ("vista.png", "vista_secciones.png", "longitudinal.dxf", "secciones.dxf", "planta.dxf"):
            os.path.exists(f"{c}/{f}") and os.remove(f"{c}/{f}")
        TA.guardar_asc(D["ter"], f"{c}/mdt.asc") if not np.isnan(D["ter"].Z).any() else TT.guardar(D["ter"], f"{c}/mdt.asc")
    return sorted(f"{c}/{f}" for f in os.listdir(c))


def llamar(fn, arg):
    try:
        return json.dumps(dict(ok=globals()[fn](json.loads(arg))))
    except ErrorTrazado as e:
        return json.dumps(dict(error=tl(str(e))))
    except Exception as e:
        import traceback; traceback.print_exc()
        return json.dumps(dict(error=f"Error inesperado: {type(e).__name__}: {e}"))
