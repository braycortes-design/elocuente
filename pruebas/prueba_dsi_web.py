"""La segunda opinión de los tractos en el reporte: apagada al abrir, cada vía se baja al encenderla, los botones llevan al
punto y un reporte sin esta capa abre igual. Arma un reporte pequeño con p5_reporte.py y datos inventados.

  python prueba_dsi_web.py [CARPETA_CAPTURAS]
"""
import io, functools, http.server, json, os, subprocess, sys, tempfile, threading
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright
from navegador import abrir

RAIZ = Path(__file__).resolve().parents[1]
PYNII = os.environ.get("PYNII", os.path.expanduser("~/venvs/dipy/bin/python"))
ARMAR = '''
import json, subprocess, sys
from pathlib import Path
import nibabel as nib, numpy as np
d, raiz = Path(sys.argv[1]), Path(sys.argv[2]); sys.path.insert(0, str(raiz / "pipeline")); import p10_dsi
A = np.diag([3., 3., 3., 1.]); A[:3, 3] = -48
def guardar(n, x): nib.save(nib.Nifti1Image(x.astype(np.float32), A), d / n); return str(d / n)
g = np.indices((32, 32, 32)) - 15.5; cer = (g ** 2).sum(0) < 14 ** 2
anat = guardar("anat.nii.gz", cer * (60 + 5 * g[0])); par = guardar("par.nii.gz", cer * 1.0)
mapa = {"lab": "c01_mano", "nombre": "Mano", "dominio": "motor", "umbral": 3.35, "serie": "Motor", "par": guardar("c01.nii.gz", (((np.indices((32, 32, 32)) - np.array([8, 16, 20])[:, None, None, None]) ** 2).sum(0) < 16) * 8.)}
S = d / "dsi"; S.mkdir(); vias = []
def via(v, l, x, les, elo=None, elegida="siempre", fibras=500):
    r = {"id": f"{v}_{l}", "via": v, "nombre": p10_dsi.nombre(v, l), "funcion": p10_dsi.VIAS[v]["funcion"], "elegida": elegida, "fibras": fibras, "vol_ml": 7.5 if fibras else 0, "lesion_mm": les, "elocuente_mm": elo}
    if fibras:
        r.update(archivo=f"dsi_{v}_{l}.tck", cerca_mm=[x, 0, 10.0])
        f = [np.c_[np.full(30, x + k % 5), np.full(30, k // 5 * 1.0), np.linspace(-30, 30, 30)].astype(np.float32) for k in range(25)]
        nib.streamlines.save(nib.streamlines.Tractogram(f, affine_to_rasmm=np.eye(4)), str(S / r["archivo"]))
    vias.append(r)
via("CST", "izq", -20, 0.0, 3.9); via("CST", "der", 20, 26.1, 25.2); via("AF", "izq", -30, 12.0, 11.0); via("AF", "der", 30, None, fibras=0); via("UF", "izq", -10, 18.0, elegida="cerca"); via("UF", "der", 10, 39.0, elegida="cerca")
R = {"programa": "DSI Studio, AutoTrack", "vias": vias, "eleccion": {"regla_mm": 20}, "comparacion": [
    {"id": "CST_izq", "nombre": "Corticoespinal izquierdo", "acuerdo": "parcial", "elocuente_pct": 74, "dsi_pct": 95, "solo_elocuente": [{"ml": 3.3, "mm": [-12.0, 6.0, -30.0], "lugar": "el hemisferio cerebeloso izquierdo"}], "solo_dsi": []},
    {"id": "AF_der", "nombre": "Arqueado derecho", "motivo": "ninguno de los dos programas encontró fibras"}]}
R["notas"] = p10_dsi.notas(R); (S / "dsi.json").write_text(json.dumps(R))
(d / "e.json").write_text(json.dumps({"mapas": [mapa], "resumenes": [{"serie": "Motor", "dominio": "motor", "resumen": {"movimiento_medio_mm": .1, "tsnr": 40, "fraccion_censurada": .05, "volumenes_censurados": 1, "gl": 90}}]}))
(d / "caso.json").write_text("{}")
sys.exit(subprocess.run([sys.executable, "-B", str(raiz / "pipeline/p5_reporte.py"), "--anat", anat, "--parenquima", par, "--entradas", str(d / "e.json"), "--salida", str(d / "reporte"),
    "--manifiesto", str(d / "caso.json"), "--umbral", "3.35", "--segunda_tractos", str(S / "dsi.json")]).returncode)
'''


def main():
    capturas = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([PYNII, "-B", "-c", ARMAR, tmp, str(RAIZ)], check=True, stdout=subprocess.DEVNULL)
        R = Path(tmp) / "reporte"; J = json.loads((R / "datos/resumen.json").read_text())
        assert J["tractos"] == [] and J["distancias"] == [] and len(J["segunda_tractos"]["vias"]) == 6
        assert "SEGUNDA OPINIÓN DE LOS TRACTOS" in J["estructurado"] and "Los tractos oficiales y sus distancias son los de Elocuente" in J["estructurado"]
        html = (RAIZ / "demo/reporte/index.html").read_text().replace("const nv = new niivue.Niivue(", "const nv = window.__nv = new niivue.Niivue(")
        (R / "index.html").write_text(html); (R / "niivue.umd.js").write_bytes((RAIZ / "demo/reporte/niivue.umd.js").read_bytes())

        class H(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(R))); threading.Thread(target=srv.serve_forever, daemon=True).start()
        errores, bajados = [], []
        with sync_playwright() as p:
            b = abrir(p, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]); g = b.new_page(viewport={"width": 1280, "height": 860}); g.set_default_timeout(60000)
            g.on("pageerror", lambda e: errores.append(str(e))); g.on("request", lambda r: bajados.append(r.url) if "dsi_" in r.url else None)
            listo = lambda: g.wait_for_function("document.querySelector('#cargando').hidden && document.querySelectorAll('#capas .capa').length > 0")
            mallas = lambda: set(g.evaluate("__nv.meshes.map(m => m.name.replace('.tck', ''))"))
            def pintado(rgb):   # píxeles del lienzo con ese tono: lo que se ve, no lo que dice la lista
                g.wait_for_timeout(500); im = Image.open(io.BytesIO(g.locator("#gl").screenshot())).convert("RGB").tobytes()
                return sum(all(abs(c - q) < 30 for c, q in zip(im[i:i + 3], rgb)) for i in range(0, len(im), 3))
            VERDE, ROSA = (185, 242, 124), (255, 163, 220)
            cruz = lambda: g.evaluate("[...__nv.frac2mm(__nv.scene.crosshairPos)].slice(0, 3).map(Math.round)")
            g.goto(f"http://127.0.0.1:{srv.server_port}/index.html"); listo()
            assert not bajados and mallas() == set() and pintado(VERDE) == 0, (bajados, mallas())
            casillas = g.locator("#capasDsi .capa"); assert [t.strip() for t in casillas.all_inner_texts()] == ["Corticoespinal", "Arqueado", "Uncinado"]
            assert not any(casillas.nth(i).locator("input").is_checked() for i in range(3))
            filas = g.locator("#dsi tbody tr"); assert filas.count() == 6
            # De la más cercana a la lesión a la más lejana; la que no tiene fibras va al final, sin botón.
            assert "Corticoespinal izquierdo" in filas.nth(0).inner_text() and "contacto" in filas.nth(0).inner_text() and "3.9" in filas.nth(0).inner_text()
            assert "Arqueado derecho" in filas.nth(5).inner_text() and "sin fibras" in filas.nth(5).inner_text() and filas.nth(5).locator("button").count() == 0
            t = g.locator("#bDsi").inner_text()
            for frase in ("siguen con los tractos de Elocuente", "pasan a 20 mm o menos de la lesión", "no está validado", "hacia el hemisferio cerebeloso izquierdo", "Conviene revisar ese borde"): assert frase in t, (frase, t)
            # «Ver» en una nota enciende esa vía y lleva la cruz al punto.
            g.locator("#dsiNotas li", has_text="sólo Elocuente").locator("button").click(); g.wait_for_function("__nv.meshes.length === 2")
            assert casillas.nth(0).locator("input").is_checked() and all(abs(x - y) <= 3 for x, y in zip(cruz(), (-12, 6, -30))), cruz()
            assert mallas() == {"dsi_CST_izq", "dsi_CST_der"} and pintado(VERDE) > 50
            assert g.evaluate("[...__nv.meshes[0].rgba255]")[:3] == [185, 242, 124]
            # Apagar una vía la quita de la imagen aunque quede otra encendida.
            casillas.nth(1).locator("input").check(); g.wait_for_function("__nv.meshes.length === 3"); assert pintado(ROSA) > 50 and pintado(VERDE) > 50
            casillas.nth(0).locator("input").uncheck(); assert pintado(VERDE) == 0 and pintado(ROSA) > 50, "un tracto apagado se sigue viendo"
            n = len(bajados); casillas.nth(0).locator("input").check(); g.wait_for_function("__nv.meshes.length === 3"); assert pintado(VERDE) > 50; assert len(bajados) == n, "se volvió a bajar"
            # Encender y apagar antes de que termine de bajar la deja apagada.
            g.evaluate("() => { const c = [...document.querySelectorAll('#capasDsi input')][2]; c.click(); c.click(); }"); g.wait_for_timeout(1500)
            assert any("dsi_UF" in x for x in bajados) and mallas() == {"dsi_CST_izq", "dsi_CST_der", "dsi_AF_izq"}, mallas()
            if capturas:
                capturas.mkdir(parents=True, exist_ok=True); g.screenshot(path=str(capturas / "dsi.png"), full_page=True)
            viejo = dict(J); viejo.pop("segunda_tractos")
            g.route("**/datos/resumen.json", lambda r: r.fulfill(json=viejo)); g.reload(); listo()
            assert g.locator("#bDsi").is_hidden() and g.locator("#capasDsi").is_hidden()
            # Lo mismo con los tractos de Elocuente.
            oficial = {**viejo, "tractos": [{"nombre": n, "var": v, "rgba": [*c, 255], "archivo": f"dsi_{a}.tck"} for n, v, c, a in (("CST izquierdo", "--cst", VERDE, "CST_izq"), ("Arqueado izquierdo", "--af", ROSA, "AF_izq"))]}
            g.unroute("**/datos/resumen.json"); g.route("**/datos/resumen.json", lambda r: r.fulfill(json=oficial)); g.reload(); listo()
            g.evaluate("() => { __nv.scene.crosshairPos = __nv.mm2frac([-12, 6, -30]); __nv.drawScene(); }")   # la cruz abre lejos de las fibras
            assert pintado(VERDE) > 50 and pintado(ROSA) > 50, (pintado(VERDE), pintado(ROSA), mallas())
            g.locator("#capas .capa", has_text="CST izquierdo").locator("input").uncheck(); assert pintado(VERDE) == 0 and pintado(ROSA) > 50, "un tracto apagado se sigue viendo"
            g.locator("#capas .capa", has_text="CST izquierdo").locator("input").check(); assert pintado(VERDE) > 50
            assert not errores, errores
            b.close()
        srv.shutdown()
    print("Segunda opinión de los tractos: apagada al abrir, se baja al encenderla, lleva al punto y el reporte anterior abre igual.")


if __name__ == "__main__":
    main()
