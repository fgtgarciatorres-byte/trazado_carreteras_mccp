#!/usr/bin/env python3
"""
trazado_anejos.py - Anejo de trazado y anejo de movimiento de tierras en Word (.docx).
Se llama desde trazado_planos.py con --anejos.   pip install python-docx matplotlib
Los textos marcados en amarillo como [Completar: ...] son decisiones del autor.
"""
import io, math, os, re
import numpy as np
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
import trazado_planta as TP
import trazado_secciones as TS
from trazado_alzado import ALZADO
from trazado_planos import num
from trazado_planta import fpk, peralte, tl

def pk(s):
    return tl(fpk(s))


class Doc:
    def __init__(self, D, titulo):
        self.d = Document(); self.nt = self.nf = 0; d = self.d; s = d.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7); s.left_margin = s.right_margin = Cm(2.5); s.top_margin = s.bottom_margin = Cm(2.5)
        for n, z, a, b in (("Normal", 11, 0, 7), ("Title", 22, 120, 6), ("Heading 1", 15, 18, 6), ("Heading 2", 12, 12, 4), ("Caption", 9, 4, 10)):
            e = d.styles[n]; e.font.name = "Calibri"; e.font.size = Pt(z); e.font.color.rgb = RGBColor(0, 0, 0) if n in ("Normal", "Caption") else RGBColor(0x1F, 0x3A, 0x5F)
            r = e.element.get_or_add_rPr().find(qn("w:rFonts")); [r.attrib.pop(k, None) for k in list(r.attrib) if "Theme" in k]; [r.set(qn("w:" + k), "Calibri") for k in ("ascii", "hAnsi", "cs", "eastAsia")]
            e.paragraph_format.space_before = Pt(a); e.paragraph_format.space_after = Pt(b); e.paragraph_format.keep_with_next = n.startswith("Head")
        d.styles["Normal"].paragraph_format.line_spacing = 1.1; d.styles["Caption"].font.bold = False; d.styles["Caption"].font.italic = True
        q = D["datos"]; lang = OxmlElement("w:lang"); lang.set(qn("w:val"), "es-ES"); d.styles["Normal"].element.get_or_add_rPr().append(lang)
        d.core_properties.title = titulo; d.core_properties.author = q.get("autor") or ""; d.core_properties.language = "es-ES"
        d.add_paragraph(titulo, style="Title"); p = d.add_paragraph(); p.add_run(q.get("titulo", "")).bold = True
        for k in ("centro", "asignatura", "fecha"):
            if q.get(k):
                d.add_paragraph(q[k]).paragraph_format.space_after = Pt(0)
        self.p("Autor: " + (q.get("autor") or "[Completar: nombre]")); d.add_page_break()
        s.header.paragraphs[0].text = f"{q.get('titulo', '')}. {titulo}"; s.header.paragraphs[0].runs[0].font.size = Pt(9)
        f = s.footer.paragraphs[0]; f.alignment = WD_ALIGN_PARAGRAPH.CENTER; r = f.add_run()
        for t, x in (("begin", None), (None, "PAGE"), ("end", None)):
            e = OxmlElement("w:fldChar" if t else "w:instrText")
            if t: e.set(qn("w:fldCharType"), t)
            else: e.text = x
            r._r.append(e)
        self.n1 = self.n2 = 0

    def h(self, t, n=1):
        if n == 1: self.n1 += 1; self.n2 = 0; t = f"{self.n1}. {t}"
        else: self.n2 += 1; t = f"{self.n1}.{self.n2}. {t}"
        self.d.add_heading(t, n)

    def p(self, t, style=None):
        p = self.d.add_paragraph(style=style)
        for u in re.split(r"(\[Completar:[^\]]*\])", t):
            r = p.add_run(u)
            if u.startswith("[Completar"): r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        return p

    def li(self, L):
        for t in L: self.p(t, "List Bullet").paragraph_format.space_after = Pt(3)

    def tabla(self, tit, cab, fil, anchos=None, z=9):
        self.nt += 1; c = self.d.add_paragraph(f"Tabla {self.nt}. {tit}", style="Caption"); c.paragraph_format.keep_with_next = True; c.paragraph_format.space_after = Pt(3)
        t = self.d.add_table(1, len(cab)); t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER; t.autofit = False
        anchos = anchos or [16 / len(cab)] * len(cab)
        for c, w in zip(t.columns, anchos): c.width = Cm(w)
        def fila(cs, vals, b=False):
            for c, v, a in zip(cs, vals, anchos):
                c.width = Cm(a); q = c.paragraphs[0]; q.paragraph_format.space_after = Pt(1); q.paragraph_format.space_before = Pt(1); r = q.add_run(str(v)); r.font.size = Pt(z); r.bold = b
                if not b and re.fullmatch(r"[−+\-]?[\d.,+∞ ]+%?", str(v)): q.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                if b or str(v) in ("INCUMPLE", "AVISO", "EXCEPCIONAL"):
                    e = OxmlElement("w:shd"); e.set(qn("w:val"), "clear"); e.set(qn("w:fill"), "D9E2EC" if b else "F8D0C8" if v == "INCUMPLE" else "FFF0C2"); c._tc.get_or_add_tcPr().append(e)
        fila(t.rows[0].cells, cab, True); e = OxmlElement("w:tblHeader"); t.rows[0]._tr.get_or_add_trPr().append(e)
        for f in fil:
            w = t.add_row(); fila(w.cells, f); w._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        self.d.add_paragraph().paragraph_format.space_after = Pt(4)

    def fig(self, f, tit, w=16):
        import matplotlib.pyplot as plt
        b = io.BytesIO(); f.savefig(b, dpi=170); plt.close(f); b.seek(0); self.nf += 1
        p = self.d.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.keep_with_next = True; p.paragraph_format.space_after = Pt(2); p.add_run().add_picture(b, width=Cm(w))
        self.d.add_paragraph(f"Figura {self.nf}. {tit}", style="Caption").alignment = WD_ALIGN_PARAGRAPH.CENTER

    def guardar(self, ruta):
        self.d.save(ruta); print("Anejo:", ruta)


def ejes(h, n=1, w=7.6):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": .3})
    f, a = plt.subplots(n, 1, figsize=(w, h), layout="constrained", sharex=n > 1)
    for q in np.atleast_1d(a):
        for ax in (q.xaxis, q.yaxis): ax.set_major_formatter(FuncFormatter(lambda v, _: num(v, 0 if abs(v - round(v)) < 1e-6 else 1)))
    return f, a


def fig_planta(D):
    f, a = ejes(5.2); t = D["ter"]; q = D["xy"]; e = D["eje"]; ex = 180
    lo, hi = q.min(0) - ex, q.max(0) + ex; i = (t.x >= lo[0]) & (t.x <= hi[0]); j = (t.y >= lo[1]) & (t.y <= hi[1]); eq = max(float(D["datos"].get("equidistancia", 1)), 1)
    Z = t.Z[np.ix_(j, i)]; niv = np.arange(math.floor(np.nanmin(Z) / eq) * eq, np.nanmax(Z) + eq, eq)
    a.contour(t.x[i], t.y[j], Z, levels=niv, colors="#b39a7d", linewidths=[1 if round(n / eq) % 5 == 0 else .4 for n in niv])
    for g in (-1, 1): a.plot(*np.array([TS.mundo(s, s["pol"][0 if g < 0 else -1][0]) for s in D["S"]]).T, color="#7a8a99", lw=.8)
    a.plot(*q.T, color="#c0261f", lw=1.8)
    for s in np.arange(0, e.longitud, 200):
        x, y = e.en(s)[:2]; u, v = e.en(s, 35)[:2]; a.plot(x, y, "o", color="#c0261f", ms=3); a.text(u, v, fpk(s)[:-4], fontsize=8, ha="left" if u > x else "right", weight="bold")
    a.set_aspect("equal"); a.set_xlim(lo[0], hi[0]); a.set_ylim(lo[1], hi[1]); a.set(xlabel="X (m)", ylabel="Y (m)"); a.xaxis.get_major_locator().set_params(nbins=5)
    for ax in (a.xaxis, a.yaxis): ax.set_major_formatter(lambda v, _: f"{v:.0f}")
    return f


def fig_perfil(D):
    f, a = ejes(3); x, zt, zr = D["f"], D["zt"], D["zr"]
    a.fill_between(x, zt, zr, where=zr < zt, color="#d9a066", alpha=.6, interpolate=True, label="Desmonte"); a.fill_between(x, zt, zr, where=zr >= zt, color="#8fb573", alpha=.6, interpolate=True, label="Terraplén")
    a.plot(x, zt, color="#5b4630", lw=1.2, label="Terreno"); a.plot(x, zr, color="#c0261f", lw=1.6, label="Rasante"); a.set(xlabel="PK (m)", ylabel="Cota (m)", xlim=(0, x[-1])); a.legend(ncols=4, fontsize=8); return f


def comprobaciones(doc, tit, C):
    orden = {"INCUMPLE": 0, "EXCEPCIONAL": 1, "AVISO": 2, "CUMPLE": 3}
    doc.tabla(tit, ["Resultado", "Elemento", "Comprobación"], [(a, tl(b), tl(c)) for a, b, c in sorted(C, key=lambda q: orden[q[0]])], [2.4, 4.4, 9.2], 8.5)


def anejo_trazado(D, ruta):
    eje, ras, t, vp, S = (D[k] for k in ("eje", "ras", "t", "vp", "S")); im, ie, kx, kc = ALZADO[vp]; d = Doc(D, "Anejo de trazado"); g = TP.grupo(vp)
    ca, cr = eje.comprobar(), ras.comprobar(eje); cs = [(a, "sección", b) for a, b in TS.comprobar_seccion(eje, t, ras=ras)]; T = TS.tramos_sin_visibilidad(D["vis"])
    pend = [q for q in ca + cr + cs if q[0] != "CUMPLE"]; inc = [q for q in pend if q[0] == "INCUMPLE"]
    d.h("Objeto")
    d.p(f"Este anejo define y justifica el trazado en planta, el alzado y la sección transversal de una carretera convencional C-{vp} de {num(eje.longitud, 0)} m. [Completar: necesidad de la actuación, puntos que une y condicionantes de partida.]")
    d.h("Normativa y datos de partida")
    d.li(["Norma 3.1-IC Trazado, de la Instrucción de Carreteras (Orden FOM/273/2016). Los números de tabla y epígrafe citados son los de esta norma.",
          f"Cartografía: {D['datos'].get('cartografia', D['ter'].nombre)}. Coordenadas {D['datos'].get('sistema', 'REGCAN95 UTM 28N')}.",
          f"Velocidad de proyecto: {vp} km/h, grupo {g}. [Completar: justificación de la velocidad de proyecto y de la clase de carretera.]",
          "Tráfico: [Completar: IMD, porcentaje de pesados y nivel de servicio en el año horizonte.]"])
    d.tabla(f"Parámetros de la norma para Vp = {vp} km/h", ["Parámetro", "Valor", "Referencia"], [
        ("Radio mínimo", f"{TP.RMIN[vp]} m", "Tabla 4.4"), ("Peralte máximo", f"{8 if g == 2 else 7} %", "Tabla 4.4"), ("Radio mínimo tras recta no limitada", f"{700 if g == 2 else 2*TP.RMIN[vp]} m", "Epígrafe 4.5"),
        ("Recta de longitud limitada", f"hasta {TP.RECTA_LIMITADA[vp]} m", "Tabla 4.2"), ("Recta mínima en S / resto", f"{num(1.39*vp, 0)} m / {num(2.78*vp, 0)} m", "Epígrafe 4.2.1"), ("Recta máxima", f"{num(16.7*vp, 0)} m", "Epígrafe 4.2.1"),
        ("Inclinación máxima / excepcional", f"{im} % / {ie} %", "Tabla 5.2"), ("Inclinación mínima / excepcional", "0,5 % / 0,2 %", "Epígrafe 5.2.1"), ("Kv mínimo convexo / cóncavo (parada)", f"{num(kx, 0)} m / {num(kc, 0)} m", "Tabla 5.3"),
        ("Longitud mínima de acuerdo vertical", f"{vp} m", "Epígrafe 5.3.2.2"), ("Distancia de parada en horizontal", f"{num(vp*2/3.6 + vp*vp/(254*TS.FL[vp]), 1)} m", "Epígrafe 3.2.1")], [7.5, 5, 3.5])
    d.h("Trazado en planta")
    R = [e.L for e in eje.elementos if e.tipo == "recta"]
    d.p(f"El eje tiene {len(R)} alineaciones rectas y {len(eje.curvas)} curvas circulares, con radios entre {num(min(c['R'] for c in eje.curvas), 0)} y {num(max(c['R'] for c in eje.curvas), 0)} m. La recta más larga mide {num(max(R, default=0), 1)} m. Las transiciones se resuelven con clotoides." if eje.curvas else "El eje es una única alineación recta.")
    d.fig(fig_planta(D), "Planta del trazado sobre el terreno")
    d.tabla("Estado de alineaciones", ["Tipo", "PK inicial", "Longitud (m)", "Radio (m)", "A", "X", "Y", "Azimut (gon)"], [(e.tipo.capitalize(), pk(e.pk), num(e.L), num(-1/(e.k0 or e.k1), 0) if e.tipo != "recta" else "∞", num(e.A, 0) if e.A else "—",
            num(e.x).replace(".", ""), num(e.y).replace(".", ""), num(TP.azimut_gon(e.th), 4)) for e in eje.elementos], [1.8, 2.2, 1.9, 1.5, 1.2, 2.4, 2.6, 2.4], 8.5)
    d.p("Radio positivo a derechas y negativo a izquierdas.")
    if eje.curvas:
        d.h("Curvas de acuerdo", 2); d.p("La longitud mínima de cada clotoide es la mayor de las que resultan de los criterios del epígrafe 4.4.3, con la velocidad específica igual a la de proyecto. La máxima es 1,5 veces la mínima.")
        d.tabla("Longitud de las clotoides (m)", ["Vértice", "R (m)", "Aceleración centrífuga", "Peralte", "Giro 1/18 rad", "Retranqueo 0,50 m", "Mínima", "Adoptada", "Máxima"],
                [(f"V{c['i']}", num(c["R"], 0), *(num(v, 1) for v in c["minimas"].values()), num(c["Lmin"], 1), " / ".join(sorted({num(c["L1"], 1), num(c["L2"], 1)})), num(1.5*c["Lmin"], 1)) for c in eje.curvas], [1.4, 1.4, 2.3, 1.6, 1.8, 2.1, 1.7, 2, 1.7], 8.5)
    if eje.curvas:
        d.h("Consistencia del trazado", 2); C, m = eje.ccr()
        d.p(f"La consistencia (4.6) se estudia de dos formas. La primera compara la tasa de cambio de curvatura de cada curva con la media ponderada del tramo, {num(m, 0)} gon/km: es buena hasta 180 gon/km de diferencia y aceptable hasta 360.")
        d.tabla("Tasa de cambio de curvatura", ["Vértice", "Longitud (m)", "CCR (gon/km)", "Diferencia con la media", "Consistencia"], [(f"V{i}", num(l, 1), num(v, 0), num(abs(v - m), 0), "Buena" if abs(v - m) <= 180 else "Aceptable" if abs(v - m) <= 360 else "No aceptable") for i, v, l in C])
        if vp < 100:
            d.p("La segunda usa la velocidad de operación V85, estimada con el modelo de Pérez-Zuriaga para carreteras convencionales españolas (revista Rutas, núm. 154, 2013), con velocidad deseada de 110 km/h y radios de 70 a 950 m. Es una estimación: no tiene en cuenta la pendiente ni la sección. [Completar: justificación del modelo adoptado.]")
            d.tabla("Velocidad de operación estimada (km/h)", ["Elemento", "PK inicial", "PK final", "Sentido creciente", "Sentido decreciente", "Máxima menos Vp"], [(q[0].capitalize(), pk(q[1]), pk(q[2]), num(q[3], 0), num(q[4], 0), num(max(q[3], q[4]) - vp, 0).replace("-", "−")) for q in eje.consistencia()])
    d.h("Comprobación de la planta", 2); comprobaciones(d, "Comprobación del trazado en planta", ca)
    d.h("Trazado en alzado"); h = D["zr"] - D["zt"]
    d.p(f"La rasante tiene {len(ras.i)} tramos de inclinación uniforme y {len(ras.ac)} acuerdo{'s' if len(ras.ac) != 1 else ''} parabólico{'s' if len(ras.ac) != 1 else ''}. La inclinación máxima es del {num(max(abs(ras.i))*100)} %. En el eje, la mayor altura de desmonte es de {num(max(0, -h.min()), 1)} m y la de terraplén, de {num(max(0, h.max()), 1)} m.")
    d.fig(fig_perfil(D), "Perfil longitudinal, con la escala vertical exagerada")
    d.tabla("Tramos de la rasante", ["PK inicial", "PK final", "Longitud (m)", "Cota inicial (m)", "Cota final (m)", "Inclinación (%)"], [(pk(ras.pk[i]), pk(ras.pk[i+1]), num(ras.pk[i+1]-ras.pk[i], 1), num(ras.zv[i]), num(ras.zv[i+1]), num(v*100).replace("-", "−")) for i, v in enumerate(ras.i)])
    if ras.ac:
        d.tabla("Acuerdos verticales", ["PK vértice", "Tipo", "Kv (m)", "Longitud (m)", "Tangente (m)", "Flecha (m)", "PK entrada", "PK salida"], [(pk(a["pk"]), tl(a["tipo"]).capitalize(), num(a["K"], 0), num(a["L"], 1), num(a["L"]/2, 1), num(a["L"]**2/(8*a["K"]), 3) if a["K"] else "0",
                pk(a["pk"]-a["L"]/2), pk(a["pk"]+a["L"]/2)) for a in ras.ac], [2, 1.9, 1.6, 2, 2.1, 1.8, 2.3, 2.3], 8.5)
    d.h("Comprobación del alzado y coordinación con la planta", 2); comprobaciones(d, "Comprobación del alzado y de la coordinación planta-alzado", cr)
    d.h("Sección transversal y peraltes")
    d.p(f"La plataforma mide {num(2*(t.carril + t.arcen))} m: dos carriles de {num(t.carril)} m y dos arcenes de {num(t.arcen)} m, con bermas de {num(t.berma)} m." + (" En las curvas de radio menor de 250 m cada carril se amplía con el sobreancho del epígrafe 7.3.5, repartido a lo largo de la clotoide." if t.vehiculo and any(c["R"] < 250 for c in eje.curvas) else "") + f" El bombeo en recta es del {num(t.bombeo, 0)} %. Los taludes son {num(t.desmonte, 1)}H:1V en desmonte y {num(t.terraplen, 1)}H:1V en terraplén. [Completar: sección de firme y drenaje longitudinal.]")
    d.p(f"El peralte gira alrededor del eje de la calzada. El bombeo del lado exterior se desvanece en la recta, antes de la clotoide, y dentro de ella se alcanza primero el {num(t.bombeo, 0)} % y después el peralte completo (4.7.2). Entre curvas unidas por una recta de longitud limitada no se recupera el bombeo: si giran al mismo lado se mantiene el {num(t.bombeo, 0)} % y, si giran a lados distintos, la calzada pasa por la horizontal en el punto medio (figuras 4.9 y 4.10).")
    x = np.unique(np.r_[np.arange(0, eje.longitud, 2.), eje.longitud]); q = np.array([TS.pendientes(eje, u, t.bombeo) for u in x]); f, a = ejes(3.6, 2)
    a[0].plot(x, [-eje.en(u)[3]*1000 for u in x], color="#1f5f99"); a[0].set_ylabel("Curvatura (1/km)\n+ a derechas"); a[1].plot(x, q[:, 0], color="#c0261f", label="Lado izquierdo"); a[1].plot(x, q[:, 1], color="#1f5f99", label="Lado derecho"); a[1].set(ylabel="Pendiente (%)\n+ sube hacia fuera", xlabel="PK (m)", xlim=(0, x[-1])); a[1].legend(fontsize=8, ncols=2)
    d.fig(f, "Diagramas de curvatura y de peraltes")
    if eje.curvas:
        d.tabla("Peralte de las curvas circulares", ["Vértice", "Radio (m)", "Sentido", "Peralte (%)", "PK inicial", "PK final"], [(f"V{c['i']}", num(c["R"], 0), "Izquierda" if c["sg"] > 0 else "Derecha", num(c["p"]) if c["p"] else "Bombeo", pk(e.pk), pk(e.pk+e.L)) for c in eje.curvas for e in eje.elementos if e.vertice == c["i"] and e.tipo == "circular"])
    comprobaciones(d, "Comprobación de la sección transversal", cs)
    d.h("Visibilidad de parada")
    d.p("Se ha simulado en los dos carriles cada 10 m, con el ojo del conductor a 1,10 m de altura y 1,50 m del borde izquierdo del carril, y un obstáculo de 0,50 m en el borde izquierdo, el centro y el borde derecho del carril. Las visuales se contrastan con la plataforma, los taludes y el terreno. No se consideran vegetación, barreras ni edificios.")
    dp = [v[2] for v in D["vis"]]; d.p(f"La distancia de parada necesaria varía entre {num(min(dp), 1)} y {num(max(dp), 1)} m, según la inclinación de la rasante.")
    if T: d.tabla("Tramos sin visibilidad de parada", ["PK inicial", "PK final", "Sentido", "Disponible (m)", "Necesaria (m)"], [(pk(a), pk(b), "PK creciente" if s > 0 else "PK decreciente", num(v, 0), num(n, 0)) for a, b, s, v, n in T])
    else: d.p("Hay visibilidad de parada a la velocidad de proyecto en todos los puntos comprobados, en los dos sentidos.")
    fin = TS.sin_eje(D["vis"])
    if any(fin.values()): d.p(f"Quedan sin comprobar los últimos {num(fin[1], 0)} m del sentido creciente y los últimos {num(fin[-1], 0)} m del decreciente, porque falta eje más allá. [Completar: visibilidad en los extremos con el trazado contiguo.]")
    T8 = TS.tramos_vis85(D["vis"])
    if T8:
        d.p("Con la velocidad V85 estimada (3.2.9) la visibilidad no basta en los tramos siguientes. Conviene estudiar un despeje, otra rasante o la señalización.")
        d.tabla("Tramos sin visibilidad de parada a la V85 estimada", ["PK inicial", "PK final", "Sentido", "Disponible (m)", "Necesaria (m)"], [(pk(a), pk(b), "PK creciente" if s > 0 else "PK decreciente", num(v, 0), num(n, 0)) for a, b, s, v, n in T8])
    d.h("Visibilidad de adelantamiento"); a32, a33 = TS.ADELANTAR[vp]; ad = D["adel"]
    d.p(f"Se ha simulado con el ojo y el vehículo contrario a 1,10 m de altura, a 1,50 m del eje. La prohibición de adelantar empieza donde la visibilidad baja de {a32} m y termina donde supera {a33} m (tablas 3.2 y 3.3). Se descartan los tramos de menos de {a33} m. Se puede adelantar en el {num(100*ad[1][1], 0)} % de la longitud en sentido creciente y en el {num(100*ad[-1][1], 0)} % en el decreciente.")
    if ad[1][0] or ad[-1][0]: d.tabla("Tramos en los que se puede adelantar", ["Sentido", "PK inicial", "PK final", "Longitud (m)"], [("PK creciente" if g > 0 else "PK decreciente", pk(a), pk(b), num(b - a, 0)) for g in (1, -1) for a, b in ad[g][0]])
    d.h("Incidencias pendientes")
    d.p((f"Hay {len(inc) + len(T)} incumplimientos que obligan a revisar el trazado. " if inc or T else "No hay incumplimientos en los criterios comprobados. ") + (f"Quedan {len(pend) - len(inc)} avisos o valores excepcionales, que conviene corregir o justificar:" if len(pend) > len(inc) else ""))
    if pend: d.li([f"{tl(b)}: {tl(c)}." for a, b, c in pend]); d.p("[Completar: corrección o justificación de cada punto.]")
    d.p("No se han comprobado las pérdidas de trazado mediante simulación en perspectiva (capítulo 6), el nivel de servicio, los carriles adicionales en rampa ni los nudos.")
    d.d.add_page_break(); d.h("Puntos del eje"); z = []
    for s in S:
        zt = float(np.interp(0, s["of"], s["zt"])); z.append((pk(s["pk"]), num(s["x"], 3).replace(".", ""), num(s["y"], 3).replace(".", ""), num(TP.azimut_gon(s["th"]), 4), num(-1/s["k"], 0) if abs(s["k"]) > 1e-9 else "∞", num(zt), num(s["zr"]), num(s["iz"]).replace("-", "−"), num(s["de"]).replace("-", "−")))
    d.tabla(f"Puntos cada {num(D['paso'], 0)} m y puntos singulares", ["PK", "X", "Y", "Azimut (gon)", "Radio (m)", "Terreno (m)", "Rasante (m)", "Pend. izq. (%)", "Pend. der. (%)"], z, [2.1, 2.3, 2.5, 2, 1.7, 1.6, 1.6, 1.3, 1.3], 8)
    d.guardar(ruta)


def anejo_tierras(D, ruta):
    t, S, V, cp, eje = (D[k] for k in ("t", "S", "V", "cp", "eje")); d = Doc(D, "Anejo de movimiento de tierras"); neto = V["D"]*cp - V["T"]
    pie = lambda s, g: s["pol"][0 if g < 0 else -1]; hom = lambda s, g: s["pol"][1 if g < 0 else -2]; al = lambda s, g: pie(s, g)[1] - hom(s, g)[1]
    hd = max((al(s, g), s["pk"]) for s in S for g in (-1, 1)); ht = max((-al(s, g), s["pk"]) for s in S for g in (-1, 1)); oc = sum((v["pk"]-u["pk"]) * sum(abs(pie(s, g)[0]) for s in (u, v) for g in (-1, 1))/2 for u, v in zip(S, S[1:]))
    d.h("Objeto"); d.p("Este anejo recoge la medición de los volúmenes de desmonte y terraplén de la explanación, su compensación y el diagrama de masas.")
    d.h("Criterios de cálculo")
    d.li([f"Perfiles transversales cada {num(D['paso'], 0)} m y en los puntos singulares de la planta: {len(S)} en total.", "Volumen entre perfiles por semisuma de áreas. Como contraste, se corrige por curvatura con el teorema de Pappus-Guldin.",
          f"Taludes: {num(t.desmonte, 1)}H:1V en desmonte y {num(t.terraplen, 1)}H:1V en terraplén. [Completar: justificación con el estudio geotécnico.]",
          f"Coeficiente de paso de desmonte a terraplén: {num(cp)}. [Completar: valor según el material; 1,00 es solo una hipótesis de partida.]",
          (f"La explanada está {num(t.firme)} m por debajo de la rasante, por el espesor del firme." if t.firme else "El firme no está definido, así que la medición llega hasta la rasante. [Completar: espesor de firme.]"),
          (f"Se retiran {num(t.tierra)} m de tierra vegetal en toda la superficie ocupada. Se mide aparte, se descuenta del desmonte y se repone bajo el terraplén. [Completar: espesor según el estudio geotécnico.]" if t.tierra else "La tierra vegetal no está definida y no se descuenta. [Completar: espesor de tierra vegetal.]"),
          "El sobreancho en curva " + ("está incluido." if t.vehiculo else "no está incluido.") + " No se incluyen saneos ni bermas intermedias."])
    d.h("Resultados")
    d.tabla("Resumen de volúmenes", ["Concepto", "Semisuma de áreas (m³)", "Corregido por curvatura (m³)"], [("Desmonte", num(V["D"], 0), num(V["Dc"], 0)), ("Terraplén", num(V["T"], 0), num(V["Tc"], 0)), *([("Tierra vegetal, aparte", num(V["V"], 0), "—")] if t.tierra else [])], [5, 5.5, 5.5])
    d.p(f"Con el coeficiente de paso adoptado {'sobran' if neto > 0 else 'faltan'} {num(abs(neto), 0)} m³" + (", que irían a vertedero o a otros usos de la obra." if neto > 0 else " de material para terraplén, que habría que traer de préstamos.") + " [Completar: procedencia o destino, aprovechamiento del material y distancia de transporte.]")
    d.p(f"El mayor talud de desmonte mide {num(hd[0], 1)} m de altura (PK {pk(hd[1])}) y el mayor de terraplén, {num(ht[0], 1)} m (PK {pk(ht[1])}). La explanación ocupa {num(oc, 0)} m² en planta.")
    x = [s["pk"] for s in S]; f, a = ejes(4.8, 2)
    a[0].fill_between(x, [s["D"] for s in S], color="#d9a066", label="Desmonte"); a[0].fill_between(x, [-s["T"] for s in S], color="#8fb573", label="Terraplén"); a[0].axhline(0, color="k", lw=.7); a[0].set_ylabel("Área (m²)"); a[0].legend(fontsize=8, ncols=2)
    a[1].plot(x, [s["ad"]*cp - s["at"] for s in S], color="#1f5f99"); a[1].axhline(0, color="k", lw=.7); a[1].set(ylabel="Volumen acumulado (m³)", xlabel="PK (m)", xlim=(0, x[-1])); d.fig(f, "Áreas por perfil y diagrama de masas")
    d.p("En el diagrama de masas, los tramos ascendentes son excedentes de desmonte y los descendentes, necesidades de terraplén. Entre dos puntos con la misma ordenada el material se compensa.")
    d.d.add_page_break(); d.h("Medición por perfiles")
    d.tabla("Cubicación", ["PK", "Área desm. (m²)", "Área terr. (m²)", "Vol. desm. (m³)", "Vol. terr. (m³)", "Acum. desm. (m³)", "Acum. terr. (m³)", "Masas (m³)"], [(pk(s["pk"]), num(s["D"]), num(s["T"]), num(s["vd"], 1), num(s["vt"], 1), num(s["ad"], 0), num(s["at"], 0), num(s["ad"]*cp - s["at"], 0).replace("-", "−")) for s in S], None, 8)
    d.guardar(ruta)


def anejo_drenaje(D, ruta):
    R = D["dren"]; q = R["d"]; d = Doc(D, "Anejo de drenaje"); n3 = lambda v: num(v, 3 if v < .1 else 2); C, U, O = R["cuencas"], R["cunetas"], R["odt"]; Pk = lambda v: pk(v) if v is not None else "—"
    d.h("Objeto"); d.p("Este anejo recoge el cálculo de los caudales de proyecto y el dimensionamiento del drenaje superficial: cunetas de plataforma y márgenes y obras de drenaje transversal.")
    d.h("Normativa y criterios")
    d.li(["Norma 5.2-IC Drenaje superficial (Orden FOM/298/2016, con la corrección de errores de 2016, la Orden FOM/185/2017 y la Resolución de 26 de marzo de 2018). Los números de tabla y epígrafe citados son los de esta norma.",
          "Períodos de retorno: 25 años en plataforma y márgenes y 100 años en drenaje transversal (1.3.2). [Completar: conformidad de la Administración Hidráulica con el período de retorno del drenaje transversal.]",
          "Las obras transversales se calculan con control de entrada y de salida según las ecuaciones de la FHWA (HDS-5), con salida libre. La norma pide la curva característica pero no fija la fórmula.",
          "La ladera situada por encima de los desmontes no vierte a las cunetas de pie. [Completar: cunetas de coronación.]"])
    d.h("Caudales"); d.h("Datos de partida", 2)
    if q.get("ejemplo"):
        d.p("[Completar: los datos de lluvia de este cálculo son inventados, solo para practicar. Hay que sustituirlos por los de un estudio de precipitaciones y volver a calcular.]")
    d.tabla("Datos de lluvia y suelo", ["Dato", "Valor", "Referencia"], [("Precipitación diaria, 25 años (mm)", num(q["Pd25"], 1), "Epígrafe 2.2.2.2"), ("Precipitación diaria, 100 años (mm)", num(q["Pd100"], 1), "Epígrafe 2.2.2.2"), ("Índice de torrencialidad", num(q["i1"], 0), "Figura 2.4"), ("Umbral de escorrentía inicial, terreno (mm)", num(q["P0t"], 1), "Tabla 2.3"), ("Umbral de escorrentía, pavimento (mm)", num(q["P0p"], 1), "Tabla 2.3"),
             ("Corrector del umbral, plataforma y márgenes", num(q["b25"]), "Epígrafe 2.2.3.4"), ("Corrector del umbral, drenaje transversal", num(q["b100"]), "Epígrafe 2.2.3.4"), ("Coeficiente de flujo difuso", num(q["ndif"], 3), "Tabla 2.1")], [8, 3.5, 4.5])
    d.p(("Fuente de la precipitación: " + q["fuente"] + "." if q.get("fuente") else "[Completar: fuente de la precipitación, años de la serie y función de distribución ajustada.]") + " [Completar: justificación del umbral de escorrentía, del grupo de suelo y del coeficiente corrector. La norma no da valores del corrector para Canarias.]")
    if C:
        d.h("Cuencas", 2); d.p("Los caudales se obtienen con el método racional (2.2). El factor de intensidad se calcula solo con el índice de torrencialidad (Fa). [Completar: contraste con curvas IDF de un pluviógrafo próximo, si las hay (Fb).]")
        d.tabla("Cuencas y caudales a 100 años", ["Cuenca", "Área (ha)", "Longitud (m)", "Pendiente (%)", "tc (min)", "P0 (mm)", "C", "I (mm/h)", "Q (m³/s)"], [(c["nom"], num(c["A"]*100), num(c["L"], 0), num(c["J"]*100, 1), num(c["tc"]*60, 1), num(c["P0"], 1), num(c["C"]), num(c["I"], 1), n3(c["Q"])) for c in C], [1.7, 1.8, 2, 2, 1.7, 1.7, 1.5, 1.8, 1.8], 8.5)
    if U:
        d.h("Drenaje de plataforma y márgenes"); d.p("Las cunetas se comprueban por tramos en régimen uniforme con la fórmula de Manning: capacidad a sección llena, velocidad máxima y resguardo de la calzada (3.2.2 y 3.4.5). La tabla da el valor más desfavorable de cada cuneta.")
        d.tabla("Cunetas", ["Cuneta", "Margen", "PK inicial", "PK final", "Pendiente (%)", "Q (l/s)", "Calado (cm)", "v (m/s)", "Resultado"], [(c["nom"], c["lado"].capitalize() or "—", Pk(c["pk"] and c["pk"][0]), Pk(c["pk"] and c["pk"][1]), f"{num(c['i'][0]*100, 1)} a {num(c['i'][1]*100, 1)}", num(c["Q"]*1000, 0), num(c["y"]*100, 1), num(c["v"]), "INCUMPLE" if c["mal"] else "CUMPLE") for c in U], [1.5, 1.9, 1.9, 1.9, 2.1, 1.4, 1.6, 1.5, 2.2], 8.5)
        d.p("[Completar: punto de vertido de cada cuneta, bajantes y arquetas.]")
    if O:
        d.h("Drenaje transversal"); d.p("Cada obra se comprueba con la dimensión mínima de la tabla 4.1 y las condiciones del epígrafe 4.4.4: altura de agua a la entrada, tipo de control, resguardo hasta la plataforma y velocidad.")
        d.tabla("Obras de drenaje transversal", ["Obra", "PK", "Cuenca", "Sección", "Longitud (m)", "Pendiente (%)", "Q (m³/s)", "Agua a la entrada (m)", "v (m/s)", "Resultado"], [(o["nom"], Pk(o["pk"]), o["cuenca"] or "—", o["sec"], num(o["L"], 1), num(o["J"]*100), n3(o["Q"]) if o["Q"] else "—", num(o["HE"]) if o["HE"] is not None else "—", num(o["v"]) if o["v"] is not None else "—", "INCUMPLE" if o["mal"] else "CUMPLE") for o in O], [1.2, 1.6, 1.4, 2.9, 1.6, 1.7, 1.4, 1.6, 1.2, 2], 8)
        V = [o for o in O if o["curva"]]
        for i in range(0, len(V), 4):
            g = V[i:i+4]; import matplotlib.pyplot as plt; ejes(1); plt.close("all"); f, a = plt.subplots((len(g) + 1) // 2, 2, figsize=(7.6, 2.5 * ((len(g) + 1) // 2)), layout="constrained", squeeze=False)
            for x, o in zip(a.flat, g):
                x.plot(*zip(*o["curva"]), color="#1f5f99"); x.axhline(1.2 * o["H"], color="#c0261f", ls="--", lw=.9); x.plot(o["Q"], o["HE"], "o", color="#c0261f", ms=4); x.set_title(f"{o['nom']}: {o['sec']}", fontsize=9); x.set(xlabel="Q (m³/s)", ylabel="Agua a la entrada (m)", xlim=(0, None), ylim=(0, None))
                for ax in (x.xaxis, x.yaxis): ax.set_major_formatter(lambda v, _: num(v, 1))
            for x in a.flat[len(g):]: x.axis("off")
            d.fig(f, "Curvas características de las obras. En trazos, 1,2 veces la altura; el punto es el caudal de proyecto")
        d.p("[Completar: sobreelevación respecto al cauce natural, protección contra la erosión a la salida y cálculo estructural.]")
    K = [k for k in R["K"] if k[0] != "CUMPLE"]; d.h("Incidencias pendientes")
    if K: comprobaciones(d, "Incumplimientos y avisos", K); d.p("[Completar: corrección o justificación de cada punto.]")
    else: d.p("No hay incumplimientos ni avisos en lo comprobado.")
    d.h("Mediciones"); M = {}
    for c in U: k = f"Cuneta {c['sec'].lower()}, {c['mat'].lower()}"; M[k] = M.get(k, 0) + c["largo"]
    for o in O: k = o["sec"].split(" × ", 1)[1] if o["num"] > 1 else o["sec"]; M[k] = M.get(k, 0) + o["L"] * o["num"]
    d.tabla("Mediciones del drenaje", ["Unidad", "Medición"], [(k, f"{num(v, 1)} m") for k, v in M.items()] + ([("Arqueta", f"{len(R['arq'])} ud")] if R["arq"] else []), [11, 5])
    d.p("La longitud de las obras es la del conducto, sin embocaduras. [Completar: embocaduras, bajantes, colectores y sumideros.]")
    d.guardar(ruta)


def generar(D, carpeta):
    if D.get("dren"):
        anejo_drenaje(D, os.path.join(carpeta, "anejo_drenaje.docx"))
    anejo_trazado(D, os.path.join(carpeta, "anejo_trazado.docx")); anejo_tierras(D, os.path.join(carpeta, "anejo_movimiento_tierras.docx"))
