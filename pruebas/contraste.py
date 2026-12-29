"""Contraste de la herramienta con resultados publicados por otros.   python pruebas/contraste.py
Cada linea: magnitud, valor publicado, valor calculado y diferencia. Falla si alguna supera su tolerancia."""
import math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "py"))
from trazado_planta import Eje, Elemento, _clot, azimut_gon
from trazado_alzado import Rasante, Terreno, kv_minimo
from trazado_secciones import Tipo, seccion

F = []; peor = 0


def ver(grupo, que, pub, cal, tol):
    global peor
    d = abs(pub - cal); F.append((grupo, que, pub, cal, d, d <= tol)); peor = max(peor, d / tol)


# 1. Listado de ISTRAM. Ramal de salida BI-10, anejo de trazado del proyecto (Diputacion Foral de Bizkaia).
#    pk, x, y, azimut (gon), curvatura al inicio y al final (+ a derechas), longitud. Clotoides de salida: R -> infinito.
G = "ISTRAM, planta"
az = lambda a: math.radians((100 - a) * .9)
def tramo(n, x, y, a, R0, R1, L, x1, y1, a1):
    e = Elemento("t", L, -1 / R0 if R0 else 0, -1 / R1 if R1 else 0, x=x, y=y, th=az(a)); u, v, th, _ = e.en(L)
    ver(G, f"{n}: X final (m)", x1, u, .003); ver(G, f"{n}: Y final (m)", y1, v, .003); ver(G, f"{n}: azimut final (gon)", a1, azimut_gon(th), .0005 + .001 / abs(R1 or R0) * 63.66)
tramo("circular R 276,4", 500739.416, 4792426.171, 86.6141, 276.4, 276.4, 16.312, 500755.460, 4792429.103, 90.3712)
tramo("clotoide A 140", 500755.460, 4792429.103, 90.3712, 276.4, None, 70.912, 500826.167, 4792433.757, 98.5376)
tramo("circular R -3500", 500826.167, 4792433.757, 98.5376, -3500, -3500, 67.783, 500893.913, 4792435.970, 97.3047)
tramo("clotoide A 15", 500893.913, 4792435.970, 97.3047, None, 20, 11.250, 500905.108, 4792435.394, 115.2096)
tramo("circular R 20", 500905.108, 4792435.394, 115.2096, 20, 20, 14.399, 500916.746, 4792427.452, 161.0423)
ver(G, "longitud de la clotoide A 140, R 276,4 (m)", 70.912, 140 ** 2 / 276.4, .001)
G = "ISTRAM, alzado"                                      # las inclinaciones salen de las cotas publicadas, redondeadas a 1 mm
r = Rasante([(80, 22.175 - (22.175 - 21.437) / (118.065 - 92.518) * 38.065, None), (118.065, 22.175, 1000), (183.352, 27.398, 300), (200, 27.398 + (27.607 - 27.398) / (191.506 - 183.352) * 16.648, None)], 40)
a, b = r.ac
for n, c, L, u, v, zu, zv in (("concavo Kv 1000", a, 51.094, 92.518, 143.612, 21.437, 24.219), ("convexo Kv 300", b, 16.307, 175.198, 191.506, 26.746, 27.607)):
    ver(G, f"{n}: longitud (m)", L, c["L"], .06); ver(G, f"{n}: PK de entrada", u, c["pk"] - c["L"] / 2, .03); ver(G, f"{n}: PK de salida", v, c["pk"] + c["L"] / 2, .03)
    ver(G, f"{n}: cota de entrada (m)", zu, float(r.z(u)), .0015); ver(G, f"{n}: cota de salida (m)", zv, float(r.z(v)), .0015)

# 2. TopoCal, manual de TopoCal Campo (fichas CAM13, CAM14 y CAM15)
G = "TopoCal"
L = 190 ** 2 / 250; x, y = _clot(L, 250); t = L / 500
for q, p, c, e in (("clotoide A 190, R 250: L (m)", 144.400, L, .0006), ("tau (gon)", 18.3856, math.degrees(t) / .9, .0001), ("X final (m)", 143.200, x, .0006), ("Y final (m)", 13.818, y, .0006),
                   ("retranqueo (m)", 3.465, y - 250 * (1 - math.cos(t)), .0006), ("Xm (m)", 72.000, x - 250 * math.sin(t), .0006)):
    ver(G, q, p, c, e)
E = Eje([dict(x=0., y=0.), dict(x=500., y=0., R=250., A1=0, A2=0), dict(x=500 + 500 * math.cos(math.radians(36)), y=500 * math.sin(math.radians(36)))], 60)
c = [q for q in E.elementos if q.tipo == "circular"][0]
ver(G, "curva R 250, 40 gon: tangente (m)", 81.230, 500 - c.pk, .0006); ver(G, "desarrollo (m)", 157.080, c.L, .0006)
m = E.en(c.pk + c.L / 2); ver(G, "externa (m)", 12.866, math.hypot(m[0] - 500, m[1]), .0006)
q = Rasante([(0, 100, None), (500, 110, 3000), (1000, 95, None)], 60).ac[0]
ver(G, "acuerdo +2 % a -3 %, Kv 3000: L (m)", 150.00, q["L"], .005); ver(G, "flecha (m)", .938, q["L"] ** 2 / (8 * q["K"]), .0006)

# 3. Seccion a media ladera: J. Cardenas Grisales, Diseno geometrico de carreteras, ejemplo 5.7
G = "Cárdenas 5.7"
g = np.arange(-200, 401, .5); X, Y = np.meshgrid(g, g[(g >= -100) & (g <= 100)])
ter = Terreno(g, g[(g >= -100) & (g <= 100)], 100 + Y / 5, "ejemplo")   # sube a la izquierda del eje, 5H:1V; cota de trabajo -0,50 m
s = seccion(Eje([dict(x=0., y=0.), dict(x=200., y=0.)], 60), Rasante([(0, 99.5, None), (200, 99.5, None)], 60), ter, Tipo(carril=3.5, arcen=4., bombeo=0, desmonte=1, terraplen=2), 100.)
ver(G, "chaflan izquierdo (m)", 10.00, -s["pol"][0][0], .001); ver(G, "chaflan derecho (m)", 10.833, s["pol"][-1][0], .001)
ver(G, "area de corte (m2)", 12.500, s["D"], .001); ver(G, "area de terraplen (m2)", 4.168, s["T"], .003)

if __name__ == "__main__":
    u = None
    for a, b, p, c, d, ok in F:
        if a != u: print(f"\n{a}"); u = a
        print(f"  {'bien ' if ok else 'FALLA'} {b:48} publicado {p:>14.4f}  calculado {c:>14.4f}  dif. {d:.4f}")
    print(f"\n{sum(f[-1] for f in F)} de {len(F)} coinciden")
    sys.exit(0 if all(f[-1] for f in F) else 1)
