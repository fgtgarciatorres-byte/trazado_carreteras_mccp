# Trazado de carreteras 3.1-IC

Herramienta web para trazar carreteras convencionales (C-40 a C-100): planta, alzado, secciones, cubicación, planos y anejos, comprobados con la Norma 3.1-IC (Orden FOM/273/2016). Hecha para trabajos del Máster ICCP de la ULPGC.

Todo se calcula en el navegador: el terreno y el proyecto no se envían a ningún servidor.

[Ver la presentación en vídeo](https://fgtgarciatorres-byte.github.io/trazado_carreteras_mccp/presentacion/Trazado_carreteras_presentacion.mp4) (1 min 42 s). La carretera y el terreno que aparecen son un ejemplo inventado, con el relieve exagerado 1,8 veces en las vistas 3D. Sus cifras son de la primera versión: la cubicación no incluía firme, cuneta, tierra vegetal ni sobreancho.

## Uso

1. **Terreno.** Abre un ASC o GeoTIFF en UTM, o cartografía con curvas de nivel en 3D (DXF o DGN V7). Un DWG hay que guardarlo antes como DXF. También hay un terreno inventado para practicar.
2. **Planta.** Coloca los vértices y arrástralos. La clotoide mínima se calcula sola si no indicas A.
3. **Alzado.** Pide una rasante y ajústala en el perfil.
4. **Tierras.** Volúmenes con firme, cuneta, tierra vegetal y sobreancho, perfiles, diagrama de masas, peraltes, desagüe y visibilidad de parada y adelantamiento.
5. **Planos.** PDF y DXF en A3 con cajetín, anejos en Word y datos (CSV, GeoJSON, 3D).

«Guardar proyecto» descarga el eje, la rasante y los datos, pero no el archivo del terreno.

La primera carga descarga el motor de Python (Pyodide) desde jsDelivr, así que necesita conexión.

## Límites

- No sustituye la revisión de la norma ni el criterio del proyectista.
- La velocidad de operación (V85) es una estimación con el modelo de Pérez-Zuriaga (revista Rutas, núm. 154, 2013). No tiene en cuenta la pendiente ni la sección.
- Firme, cuneta y tierra vegetal parten de valores habituales, no calculados: hay que cambiarlos por los del proyecto.
- No comprueba las pérdidas de trazado en perspectiva, el nivel de servicio ni los carriles adicionales.
- No calcula muros, estructuras, firmes, drenaje, intersecciones ni autovías.

## Contraste

`python pruebas/contraste.py` compara el cálculo con resultados publicados: un listado de ISTRAM (ramal BI-10, Diputación Foral de Bizkaia), un ejemplo del manual de TopoCal y otro de Cárdenas. Coinciden 41 valores de 41. Cubre alineaciones, acuerdos y una cubicación sencilla. Falta contrastar un proyecto completo con terreno real.

## Publicarla en GitHub Pages

En *Settings > Pages*, elige *Deploy from a branch*, rama `main` y carpeta `/ (root)`.

## Usar los programas sin la web

Los módulos de `py/` funcionan también desde la consola con Python 3.10 o posterior:

```
pip install numpy scipy matplotlib ezdxf python-docx
cd py
python trazado_planta.py ../ejemplo/ejemplo_vertices.csv --vp 60
python trazado_alzado.py ../ejemplo/ejemplo_vertices.csv --terreno-prueba 7
python trazado_planos.py ../ejemplo/ejemplo_vertices.csv salida_alzado/rasante.csv --mdt salida_alzado/terreno_prueba.asc --anejos
```

## Componentes de terceros

- [Pyodide](https://pyodide.org) (MPL 2.0), desde jsDelivr.
- `lib/`: ezdxf, python-docx y geotiff.js (MIT).
- `fuentes/`: Barlow y Liberation Sans (SIL Open Font License 1.1).
