"""La capa «contra los otros movimientos» en el visor del reporte: apagada al abrir, atenúa el mapa oficial sin perderlo y
desaparece si el reporte no la trae. Arma un reporte pequeño con p5_reporte.py y datos inventados.

  python prueba_movimientos_web.py [CARPETA_CAPTURAS]
"""
import functools, http.server, json, os, subprocess, sys, tempfile, threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from navegador import abrir

RAIZ = Path(__file__).resolve().parents[1]
PYNII = os.environ.get("PYNII", os.path.expanduser("~/venvs/dipy/bin/python"))
ARMAR = '''
import json, subprocess, sys
from pathlib import Path
import nibabel as nib, numpy as np
d, raiz = Path(sys.argv[1]), Path(sys.argv[2]); A = np.diag([3., 3., 3., 1.]); A[:3, 3] = -48
def guardar(n, x): nib.save(nib.Nifti1Image(x.astype(np.float32), A), d / n); return str(d / n)
g = np.indices((32, 32, 32)) - 15.5; cer = (g ** 2).sum(0) < 14 ** 2
bola = lambda c, r: ((np.indices((32, 32, 32)) - np.array(c)[:, None, None, None]) ** 2).sum(0) < r * r
anat = guardar("anat.nii.gz", cer * (60 + 5 * g[0])); par = guardar("par.nii.gz", cer * 1.0)
(d / "em").mkdir(); mapas, em = [], {}
for k, (n, c) in enumerate({"Mano": (8, 16, 20), "Pie": (15, 16, 24), "Labios": (7, 18, 14)}.items()):
    lab = "c01_" + n.lower(); u = 3.35
    mapas.append({"lab": lab, "nombre": n, "dominio": "motor", "umbral": u, "serie": "Motor", "par": guardar(lab + ".nii.gz", bola(c, 4) * 8. + bola((22, 16, 20), 3) * 5.)})
    otros = guardar("em/" + lab + ".nii.gz", bola(c, 3) * 6.)
    em[lab] = {"archivo": lab + ".nii.gz", "contra": []}
(d / "em/entre_movimientos.json").write_text(json.dumps({"piso": 2, "mapas": em, "omitidas": [{"serie": "Motor 2", "motivo": "no se pudo calcular con lo que guardó AFNI"}]}))
(d / "e.json").write_text(json.dumps({"mapas": mapas, "resumenes": [{"serie": "Motor", "dominio": "motor", "resumen": {"movimiento_medio_mm": .1, "tsnr": 40, "fraccion_censurada": .05, "volumenes_censurados": 1, "gl": 90}}]}))
(d / "caso.json").write_text("{}")
sys.exit(subprocess.run([sys.executable, "-B", str(raiz / "pipeline/p5_reporte.py"), "--anat", anat, "--parenquima", par, "--entradas", str(d / "e.json"), "--salida", str(d / "reporte"),
    "--manifiesto", str(d / "caso.json"), "--umbral", "3.35", "--movimientos", str(d / "em/entre_movimientos.json")]).returncode)
'''


def main():
    capturas = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([PYNII, "-B", "-c", ARMAR, tmp, str(RAIZ)], check=True, stdout=subprocess.DEVNULL)
        R = Path(tmp) / "reporte"; J = json.loads((R / "datos/resumen.json").read_text())
        assert [m["nombre"] for m in J["movimientos"]["mapas"]] == ["Mano", "Pie", "Labios"]
        for m in J["movimientos"]["mapas"]:
            assert 0 < m["ambos_ml"] <= m["otros_ml"] < m["reposo_ml"], m
        html = (RAIZ / "demo/reporte/index.html").read_text().replace("const nv = new niivue.Niivue(", "const nv = window.__nv = new niivue.Niivue(")
        (R / "index.html").write_text(html); (R / "niivue.umd.js").write_bytes((RAIZ / "demo/reporte/niivue.umd.js").read_bytes())

        class H(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(R))); threading.Thread(target=srv.serve_forever, daemon=True).start()
        errores = []
        with sync_playwright() as p:
            b = abrir(p, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]); g = b.new_page(viewport={"width": 1280, "height": 860}); g.set_default_timeout(60000)
            g.on("pageerror", lambda e: errores.append(str(e)))
            url = f"http://127.0.0.1:{srv.server_port}/index.html"
            opac = lambda: g.evaluate("Object.fromEntries(__nv.volumes.map(v => [v.name.replace('.nii.gz', ''), Math.round(v.opacity * 100) / 100]))")
            listo = lambda: g.wait_for_function("document.querySelector('#cargando').hidden && document.querySelectorAll('#capas .capa').length > 3")
            g.goto(url); listo()
            casilla = g.get_by_label("Contra los otros movimientos"); o = opac()
            assert not casilla.is_checked() and [o[f"t_c01_{k}"] for k in ("mano", "pie", "labios")] == [.85] * 3 and o["mov_c01_mano"] == 0, o
            assert g.locator("#mov tbody tr").count() == 3 and "no el mapa oficial" in g.locator("#bMov").inner_text() and "Motor 2: sin esta comparación" in g.locator("#movNota").inner_text()
            casilla.check(); o = opac(); assert (o["t_c01_pie"], o["mov_c01_pie"]) == (.25, .95), o
            g.get_by_label("Pie", exact=True).uncheck(); o = opac(); assert (o["t_c01_pie"], o["mov_c01_pie"], o["mov_c01_mano"]) == (0, 0, .95), o
            casilla.uncheck(); g.get_by_label("Pie", exact=True).check(); o = opac(); assert (o["t_c01_pie"], o["mov_c01_pie"], o["t_c01_mano"]) == (.85, 0, .85), o
            antes = g.evaluate("[...__nv.scene.crosshairPos]"); g.locator("#mov .ver").nth(1).click()
            assert casilla.is_checked() and g.evaluate("[...__nv.scene.crosshairPos]") != antes
            minimo = lambda n: g.evaluate("n => __nv.volumes.find(v => v.name.startsWith(n)).cal_min", n)
            g.locator("#umbral").evaluate("e => { e.value = 5; e.dispatchEvent(new Event('input')); }"); assert minimo("mov_c01_mano") == minimo("t_c01_mano") == 5
            g.locator("#porMapa").click(); assert minimo("mov_c01_mano") == minimo("t_c01_mano") == 3.35
            if capturas:
                capturas.mkdir(parents=True, exist_ok=True); g.wait_for_timeout(400); g.screenshot(path=str(capturas / "movimientos.png"))
            # Un reporte de antes, sin esta capa, abre igual.
            viejo = {**J, "mapas": [{k: v for k, v in m.items() if not k.startswith("movimiento")} for m in J["mapas"]]}; viejo.pop("movimientos")
            g.route("**/datos/resumen.json", lambda r: r.fulfill(json=viejo)); g.reload(); listo()
            assert g.locator("#bMov").is_hidden() and g.get_by_label("Contra los otros movimientos").count() == 0
            assert not errores, errores
            b.close()
        srv.shutdown()
    print("Capa de movimientos: apagada al abrir, atenúa y devuelve el mapa oficial, lleva al punto y el reporte anterior abre igual.")


if __name__ == "__main__":
    main()
