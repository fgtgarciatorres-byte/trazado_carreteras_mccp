/* Ejecuta los módulos de Python en segundo plano con Pyodide. */
const V = '0.28.3', MOD = ['trazado_planta', 'trazado_alzado', 'trazado_secciones', 'trazado_terreno', 'trazado_dgn', 'trazado_montar', 'trazado_planos', 'trazado_anejos', 'web'];
const LOCAL = new URL(location).searchParams.get('base'), BASE = LOCAL ? new URL(LOCAL, location.origin).href : `https://cdn.jsdelivr.net/pyodide/v${V}/full/`;
if (new URL(BASE).origin !== location.origin && !BASE.startsWith('https://cdn.jsdelivr.net/')) throw Error('origen no permitido');
importScripts(BASE + 'pyodide.js');
const VER = new URL(location).searchParams.get('v') || '0'; // cambia con cada versión para no usar copias guardadas
let py, doc = false;
importScripts('lib/geotiff-2.1.3.js');
/* El GeoTIFF se descodifica aquí: rasterio no funciona en el navegador con archivos que llevan sistema de coordenadas. */
async function leerTif(datos) {
  const im = await (await GeoTIFF.fromArrayBuffer(datos)).getImage(), k = im.getGeoKeys() || {}, f = im.fileDirectory;
  if (k.GTModelTypeGeoKey === 2) throw Error('el modelo está en grados; pásalo a UTM (EPSG:4083 en Canarias)');
  const o = f.ModelTransformation, e = f.ModelPixelScale, c = f.ModelTiepoint;
  if (o && (o[1] || o[4])) throw Error('el modelo está girado; remuestréalo en QGIS');
  if (!o && !(e && c)) throw Error('el GeoTIFF no lleva coordenadas');
  const dx = o ? o[0] : e[0], dy = o ? -o[5] : e[1], m = k.GTRasterTypeGeoKey === 2 ? 0 : .5, x = o ? o[3] : c[3] - c[0] * dx, y = o ? o[7] : c[4] + c[1] * dy;
  if (im.getWidth() * im.getHeight() > 6e7) throw Error('el modelo es demasiado grande; recorta la zona del trazado en QGIS');
  const z = Float32Array.from((await im.readRasters({ samples: [0] }))[0]), s = im.getGDALNoData();
  return [new Uint8Array(z.buffer), { ancho: im.getWidth(), alto: im.getHeight(), dx, dy, x: x + m * dx, y: y - m * dy, sin: Number.isFinite(s) ? s : null }];
}
const paso = t => postMessage({ paso: t });
const traer = async (u, d) => { const r = await fetch(u); if (!r.ok) throw Error(`no se pudo descargar ${u}`); py.FS.writeFile(d, new Uint8Array(await r.arrayBuffer())); };
const listo = (async () => {
  paso('Descargando el motor de cálculo…');
  py = await loadPyodide({ indexURL: BASE });
  paso('Cargando las bibliotecas numéricas…');
  await py.loadPackage(['numpy', 'scipy', 'contourpy']);
  paso('Preparando los módulos de trazado…');
  py.FS.mkdirTree('/home/pyodide/fuentes');
  await Promise.all([...MOD.map(m => traer(`py/${m}.py?v=${VER}`, `/home/pyodide/${m}.py`)), traer('ejemplo/ejemplo_vertices.csv', '/home/pyodide/ejemplo_vertices.csv')]);
  await py.runPythonAsync('import os\nos.environ["MPLBACKEND"] = "Agg"\nimport web');
  postMessage({ listo: true });
})().catch(e => postMessage({ fallo: String(e.message || e) }));

async function ruedas(...n) { for (const f of n) { await traer('lib/' + f, '/tmp/' + f); await py.runPythonAsync(`import zipfile, site\nzipfile.ZipFile("/tmp/${f}").extractall(site.getsitepackages()[0])\nimport importlib; importlib.invalidate_caches()`); } }
let dxf = false;
async function conDxf() { if (dxf) return; paso('Cargando el lector de DXF…'); await py.loadPackage(['pyparsing', 'typing-extensions', 'fonttools']); await ruedas('ezdxf-1.4.5-py3-none-any.whl'); dxf = true; }
async function conDoc() {
  await conDxf(); if (doc) return; paso('Cargando las bibliotecas de planos y Word…');
  await py.loadPackage(['matplotlib', 'pillow', 'lxml']); await ruedas('python_docx-1.2.0-py3-none-any.whl');
  await traer('fuentes/LiberationSans-Regular.ttf', '/home/pyodide/fuentes/LiberationSans-Regular.ttf'); doc = true;
}
let cola = listo;
onmessage = ({ data: { id, fn, arg, archivo } }) => {
  cola = cola.then(async () => {
    try {
      if (archivo) {
        arg.ruta = '/tmp/' + archivo.nombre; let d = new Uint8Array(archivo.datos);
        if (/\.tiff?$/i.test(archivo.nombre)) { try { [d, arg.raster] = await leerTif(archivo.datos); arg.rotulo = archivo.rotulo; } catch (e) { return postMessage({ id, error: 'No se ha podido leer el GeoTIFF: ' + (e.message || e) }); } }
        py.FS.writeFile(arg.ruta, d);
      }
      if (/\.dxf$/i.test(arg?.ruta || '')) await conDxf();
      if (fn === 'documentos') { await conDoc(); paso('Generando los documentos…'); }
      py.globals.set('_a', JSON.stringify(arg ?? null));
      const r = JSON.parse(py.runPython(`web.llamar("${fn}", _a)`));
      if (fn === 'documentos' && r.ok) r.ok = r.ok.map(f => ({ nombre: f.split('/').pop(), datos: py.FS.readFile(f) }));
      postMessage({ id, ...r });
    } catch (e) { postMessage({ id, error: 'Error inesperado: ' + String(e.message || e).split('\n').filter(Boolean).pop() }); }
  });
};
