"""Comprueba métricas y fuentes del reporte en Chromium sobre un caso de prueba.

Uso: python pruebas/prueba_mriqc_web.py CARPETA_REPORTE CARPETA_CAPTURAS
Usar únicamente un caso sintético o público: guarda capturas del reporte.
"""
import functools
import http.server
import json
from pathlib import Path
import sys
import threading

from playwright.sync_api import sync_playwright
from navegador import abrir


def main():
    reporte, capturas = (Path(x).resolve() for x in sys.argv[1:3])
    datos = json.loads((reporte / "datos/resumen.json").read_text())
    mriqc = datos["mriqc"]
    assert mriqc["corridas"], "Se requieren resultados MRIQC para esta prueba."
    capturas.mkdir(parents=True, exist_ok=True)
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(Handler, directory=str(reporte))
    servidor = http.server.ThreadingHTTPServer(("localhost", 0), handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    errores = []
    try:
        with sync_playwright() as pw:
            navegador = abrir(pw, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            pagina = navegador.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            pagina.set_default_timeout(90000)
            pagina.on("pageerror", lambda error: errores.append(str(error)))
            pagina.goto(f"http://localhost:{servidor.server_port}/index.html")
            pagina.locator("#mriqcTabla").wait_for(state="visible")
            assert pagina.locator("#mriqcTabla tbody tr").count() == len(mriqc["definiciones"])
            visibles = pagina.locator("#mriqcTabla .valor").all_text_contents()
            esperados = pagina.evaluate("""m => m.definiciones.flatMap(d => m.corridas.map(c => {
                const v = c.metricas.find(x => x.clave === d.clave)?.valor;
                return typeof v === 'number' && Number.isFinite(v)
                  ? new Intl.NumberFormat('es-MX', {maximumSignificantDigits: 5}).format(v)
                  : 'No disponible';
            }))""", mriqc)
            assert visibles == esperados, "Los valores visibles difieren del resumen."
            for corrida in mriqc["corridas"]:
                extracto = json.loads((reporte / "datos" / corrida["json"]).read_text())
                for metrica in corrida["metricas"]:
                    assert extracto[metrica["clave"]] == metrica["valor"]
            enlaces = pagina.locator("#bMRIQC a").evaluate_all("els => [...new Set(els.map(e => e.href))]")
            for enlace in enlaces:
                if enlace.startswith(f"http://localhost:{servidor.server_port}/"):
                    assert pagina.request.get(enlace).ok, "Fuente no accesible: " + enlace
            pagina.locator("#bMRIQC").evaluate("e => e.scrollIntoView({block: 'start'})")
            pagina.screenshot(path=str(capturas / "mriqc.png"))
            for ancho in (1024, 390):
                pagina.set_viewport_size({"width": ancho, "height": 1000})
                assert pagina.locator("#bMRIQC").evaluate("e => e.getBoundingClientRect().right <= innerWidth"), "MRIQC se sale de la pantalla."
            # Un reporte anterior o sin MRIQC debe seguir cargando y explicar la ausencia.
            sin_mriqc = {k: v for k, v in datos.items() if k != "mriqc"}
            pagina.route("**/datos/resumen.json", lambda route: route.fulfill(json=sin_mriqc))
            pagina.reload()
            pagina.wait_for_function("document.querySelector('#caso').textContent !== 'Caso de demostración con datos públicos'")
            assert pagina.locator("#mriqcTabla").is_hidden()
            assert "No hay resultados" in pagina.locator("#mriqcDescripcion").inner_text()
            assert not errores, errores
            navegador.close()
    finally:
        servidor.shutdown()
        servidor.server_close()
    print(f"MRIQC: {len(mriqc['corridas'])} corridas, valores y fuentes verificados; vista sin MRIQC compatible.")


if __name__ == "__main__":
    main()
