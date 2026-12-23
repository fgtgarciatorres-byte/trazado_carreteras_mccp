"""
trazado_dgn.py - Lector minimo de DGN de MicroStation V7 (2D y 3D), sin dependencias salvo numpy.
Lee lineas, polilineas, formas, curvas, elipses, arcos y textos (su punto de insercion).
No lee DGN V8 ni celdas compartidas.
"""
import struct
import numpy as np
from trazado_planta import ErrorTrazado

NOMBRES = {3: "LINE", 4: "LINESTRING", 6: "SHAPE", 11: "CURVE", 15: "ELLIPSE", 16: "ARC", 17: "TEXT", 21: "BSPLINE"}


def _i32(b, p):                                           # entero de 32 bits con palabras intercambiadas (PDP-11)
    hi, lo = struct.unpack_from("<hH", b, p)
    return hi * 65536 + lo


def _vax(b, p):                                           # real D_float de VAX
    a = struct.unpack_from("<4H", b, p); e = (a[0] >> 7) & 0xFF
    if e == 0:
        return 0.0
    m = ((a[0] & 0x7F) | 0x80) << 48 | a[1] << 32 | a[2] << 16 | a[3]
    return (-1 if a[0] & 0x8000 else 1) * m * 2.0 ** (e - 128 - 56)


def leer(ruta):
    """[(nivel, tipo, matriz Nx3)] en unidades principales."""
    b = open(ruta, "rb").read()
    if b[:8] == bytes.fromhex("d0cf11e0a1b11ae1"):
        raise ErrorTrazado("es un DGN V8; guardelo como V7 o como DXF desde MicroStation o QGIS")
    if len(b) < 1264 or b[1] & 0x7F != 9:
        raise ErrorTrazado("el archivo no es un DGN V7 valido")
    d3 = bool(b[1214] & 0x40); sub, uor = _i32(b, 1112), _i32(b, 1116); e = 1.0 / (sub * uor) if sub * uor else 1.0
    o = np.array([_vax(b, 1240 + 8 * i) * e for i in range(3)]); n = 3 if d3 else 2; paso = 4 * n
    def puntos(p, k):
        a = np.frombuffer(b, "<u2", k * n * 2, p).reshape(k, n, 2).astype(np.int64); v = a[..., 0] * 65536 + a[..., 1]; v = np.where(v >= 2**31, v - 2**32, v)
        r = np.zeros((k, 3)); r[:, :n] = v * e; r[:, :n] -= o[:n]
        return r
    def centro(p):
        r = np.zeros((1, 3)); r[0, :n] = [_vax(b, p + 8 * i) * e - o[i] for i in range(n)]
        return r
    out, p = [], 0
    while p + 4 <= len(b) and b[p:p+2] != b"\xff\xff":
        t, fin = b[p+1] & 0x7F, p + 4 + 2 * struct.unpack_from("<H", b, p + 2)[0]
        if fin > len(b):
            break
        if t in NOMBRES and not b[p+1] & 0x80:
            c = None
            try:
                if t == 3:
                    c = puntos(p + 36, 2)
                elif t in (4, 6, 11, 21):
                    k = struct.unpack_from("<H", b, p + 36)[0]
                    if p + 38 + k * paso <= fin and k:
                        c = puntos(p + 38, k)
                elif t == 15:
                    c = centro(p + (68 if d3 else 56))
                elif t == 16:
                    c = centro(p + (76 if d3 else 64))
                elif t == 17:
                    c = puntos(p + (62 if d3 else 50), 1)
            except (struct.error, ValueError):
                c = None
            if c is not None:
                out.append((str(b[p] & 0x3F), NOMBRES[t], c))
        p = fin
    if not out:
        raise ErrorTrazado("el DGN no contiene geometria que se pueda leer")
    return out
