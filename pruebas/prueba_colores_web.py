"""Color de los mapas en el visor del reporte: uno solo va en rojo-amarillo, varios llevan cada uno su escala, la barra de
color dice los valores de t y la lesión es un contorno que no tapa. Arma el reporte con p5 y p6 y datos inventados.

  python prueba_colores_web.py [CARPETA_CAPTURAS]
"""
import functools, http.server, io, json, os, subprocess, sys, tempfile, threading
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
d, raiz = Path(sys.argv[1]), Path(sys.argv[2]); A = np.diag([3., 3., 3., 1.]); A[:3, 3] = -48
def guardar(n, x): nib.save(nib.Nifti1Image(x.astype(np.float32), A), d / n); return str(d / n)
g = np.indices((32, 32, 32)); cer = ((g - 15.5) ** 2).sum(0) < 14 ** 2
def bola(c, r): return ((g - np.array(c)[:, None, None, None]) ** 2).sum(0) < r * r
anat = guardar("anat.nii.gz", cer * (60 + 5 * (g[0] - 15.5))); par = guardar("par.nii.gz", cer * 1.0); les = guardar("les.nii.gz", bola((16, 9, 14), 4.5) * 1.0)
mapas = []
for n, dom, c in (("Verbos", "lenguaje", (6, 20, 15)), ("Mano", "motor", (8, 16, 21)), ("Pie", "motor", (15, 16, 25)), ("Labios", "motor", (7, 13, 14))):
    dist = np.sqrt(((g - np.array(c)[:, None, None, None]) ** 2).sum(0))
    mapas.append({"lab": "c01_" + n.lower(), "nombre": n, "dominio": dom, "umbral": 3.35, "serie": n, "par": guardar(n + ".nii.gz", np.where(dist < 4, 9 - 1.4 * dist, 0) * cer)})
(d / "e.json").write_text(json.dumps({"mapas": mapas, "resumenes": [{"serie": "Motor", "dominio": "motor", "resumen": {"movimiento_medio_mm": .1, "tsnr": 40, "fraccion_censurada": .05, "volumenes_censurados": 1, "gl": 90}}]}))
(d / "caso.json").write_text("{}")
comun = ["--anat", anat, "--parenquima", par, "--entradas", str(d / "e.json"), "--umbral", "3.35"]
subprocess.run([sys.executable, "-B", str(raiz / "pipeline/p6_bisturi.py"), *comun, "--lesion", les, "--salida", str(d / "bisturi")], check=True)
subprocess.run([sys.executable, "-B", str(raiz / "pipeline/p5_reporte.py"), *comun, "--bisturi", str(d / "bisturi"), "--manifiesto", str(d / "caso.json"), "--salida", str(d / "reporte")], check=True)
'''


def main():
    capturas = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([PYNII, "-B", "-c", ARMAR, tmp, str(RAIZ)], check=True, stdout=subprocess.DEVNULL)
        R = Path(tmp) / "reporte"
        html = (RAIZ / "demo/reporte/index.html").read_text().replace("const nv = new niivue.Niivue(", "const nv = window.__nv = new niivue.Niivue(")
        (R / "index.html").write_text(html); (R / "niivue.umd.js").write_bytes((RAIZ / "demo/reporte/niivue.umd.js").read_bytes())

        class H(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(R))); threading.Thread(target=srv.serve_forever, daemon=True).start()
        errores = []
        with sync_playwright() as p:
            b = abrir(p, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]); g = b.new_page(viewport={"width": 1280, "height": 900}); g.set_default_timeout(60000)
            g.on("pageerror", lambda e: errores.append(str(e)))
            g.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
            g.wait_for_function("document.querySelector('#cargando').hidden && document.querySelectorAll('#capas .capa').length > 4")
            escala = lambda: g.evaluate("Object.fromEntries(__nv.volumes.filter(v => /^t_/.test(v.name)).map(v => [v.name.slice(6, -7), v.colormap]))")
            barras = lambda: [" ".join(x.split()) for x in g.locator("#leyenda > span").all_inner_texts()]
            def poner(*nombres):
                for n in ("Verbos", "Mano", "Pie", "Labios"): g.get_by_label(n, exact=True).set_checked(n in nombres)
            def ir(mm): g.evaluate("mm => { __nv.scene.crosshairPos = __nv.mm2frac(mm); __nv.createOnLocationChange(); __nv.drawScene(); }", mm)
            def pixeles(cond):
                g.wait_for_timeout(300); im = Image.open(io.BytesIO(g.locator("#gl").screenshot())).convert("RGB")
                return sum(n for n, q in im.getcolors(1 << 24) if cond(*q))
            calor, azul = (lambda r, v, a: r > 190 and a < 90 and r - a > 120), (lambda r, v, a: a > 190 and r < 150 and a - r > 90)

            # Varios encendidos: el primero en rojo-amarillo y cada quien con su escala, también en la tabla del bisturí.
            assert escala() == {"verbos": "calor", "mano": "azul", "pie": "violeta", "labios": "verde"}, escala()
            assert len(barras()) == 4 and barras()[0].startswith("Verbos, t 3.4"), barras()
            ir([-24, 0, 15]); assert pixeles(azul) > 50, "la mano no se ve en azul"
            de_capas = g.evaluate("[...document.querySelectorAll('#capas .capa')].slice(0, 4).map(e => [e.textContent.trim(), getComputedStyle(e.querySelector('.chip')).backgroundImage])")
            assert len({c for _, c in de_capas}) == 4, de_capas
            del_bisturi = dict(g.evaluate("[...document.querySelectorAll('#punta .nom')].map(e => [e.textContent.trim(), getComputedStyle(e.querySelector('.chip')).backgroundImage])"))
            assert all(del_bisturi[n] == c for n, c in de_capas), (del_bisturi, de_capas)

            # Uno solo, el que sea: rojo-amarillo, y ningún otro mapa se queda con esa escala.
            for n in ("Verbos", "Mano", "Pie", "Labios"):
                poner(n); e = escala(); assert e[n.lower()] == "calor" and list(e.values()).count("calor") == 1, (n, e)
                assert len(barras()) == 1 and barras()[0].startswith(n + ", t 3.4"), barras()
            ir([-27, -9, -6]); assert pixeles(calor) > 50 and pixeles(azul) == 0, (pixeles(calor), pixeles(azul))
            if capturas:
                capturas.mkdir(parents=True, exist_ok=True); g.screenshot(path=str(capturas / "colores.png"))

            # La barra sigue al umbral, y al volver a encender todo regresa cada escala.
            g.locator("#umbral").evaluate("e => { e.value = 5; e.dispatchEvent(new Event('input')); }"); assert barras()[0].startswith("Labios, t 5.0"), barras()
            g.locator("#porMapa").click(); assert barras()[0].startswith("Labios, t 3.4"), barras()
            poner("Verbos", "Mano", "Pie", "Labios"); assert escala()["labios"] == "verde" and escala()["verbos"] == "calor"
            poner(); assert barras() == [] and g.locator("#leyenda").is_hidden() and pixeles(calor) == 0

            # Lesión: orilla blanca (3), filo negro (2), interior libre (1); el bisturí sigue leyendo «dentro» en las tres.
            valores = g.evaluate("(() => { const n = {}; for (const x of __nv.volumes.find(v => v.name === 'lesion.nii.gz').img) n[x] = (n[x] || 0) + 1; return n; })()")
            assert set(valores) == {"0", "1", "2", "3"} and valores["1"] > 0, valores
            total = json.loads((R / "datos/bisturi.json").read_text())["lesion"]["vol_ml"] * 1000 / 27
            assert round(total) == valores["1"] + valores["2"] + valores["3"], (total, valores)
            for mm in ([0, -21, -6], [0, -21, 3]):
                ir(mm); assert g.locator("#p0 .mm").inner_text() == "dentro", (mm, g.locator("#p0 .mm").inner_text())
            assert not errores, errores
            b.close()
        srv.shutdown()
    print("Colores: un mapa solo en rojo-amarillo, varios con su escala, barra de t al día y lesión en contorno.")


if __name__ == "__main__":
    main()
