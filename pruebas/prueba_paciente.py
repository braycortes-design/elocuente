"""Preparación, pantalla completa y captura de la pantalla del paciente con datos sintéticos.

Uso: python pruebas/prueba_paciente.py [carpeta_salida]
Requiere Playwright y Chromium; no usa el servidor de análisis ni casos clínicos.
"""
import functools
import http.server
import json
from pathlib import Path
import sys
import threading

from playwright.sync_api import sync_playwright, expect
from navegador import abrir


APP = Path(__file__).resolve().parents[1] / "app"
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/elocuente-paciente").resolve()
OUT.mkdir(parents=True, exist_ok=True)
PARADIGMA = {
    "id": "prueba_pantalla", "nombre": "Prueba de pantalla",
    "instrucciones": "Lee las instrucciones.\nEspera a que empiece la tarea.",
    "secuencia": [
        {"condicion": "reposo", "duracion": 0.4, "estimulo": {"clase": "fijacion"}},
        {"condicion": "palabras", "duracion": 1.2, "estimulo": {"clase": "letra", "texto": "A"}},
        {"condicion": "reposo", "duracion": 0.4, "estimulo": {"clase": "fijacion"}},
    ],
}


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("localhost", 0), functools.partial(Handler, directory=str(APP)))
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://localhost:{server.server_port}"
try:
    with sync_playwright() as p:
        browser = abrir(p)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, screen={"width": 1920, "height": 1080})
        # Chromium headless fija screen al tamaño solicitado en window.open. Emular aquí el monitor
        # externo físico; la Fullscreen API, sus permisos y sus eventos siguen siendo los del navegador.
        ctx.add_init_script("""Object.defineProperties(screen, {
            width: {get: () => 1920}, height: {get: () => 1080}
        });""")
        errors = []
        ctx.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))
        for width, height in [(1440, 900), (1024, 768), (390, 844)]:
            # set_viewport_size también cambia screen en Playwright; conservar monitor mayor que ventana.
            preview = browser.new_context(viewport={"width": width, "height": height}, screen={"width": 1920, "height": 1080})
            sola = preview.new_page()
            sola.goto(base + "/paciente.html")
            expect(sola.locator("#abrirConsola")).to_be_visible()
            expect(sola.locator("#bFS")).to_be_hidden()
            expect(sola.locator("#bienvenida")).to_be_visible()
            assert sola.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert sola.evaluate("document.querySelector('#bienvenida').getBoundingClientRect().bottom <= document.querySelector('#aviso').getBoundingClientRect().top")
            sola.screenshot(path=str(OUT / f"preparacion-{width}.png"))
            preview.close()

        consola = ctx.new_page()
        consola.goto(base + "/index.html")
        with ctx.expect_page() as popup:
            consola.click("#bAbrir")
        paciente = popup.value
        paciente.wait_for_load_state()
        paciente.bring_to_front()
        consola.evaluate("p => enviar({t:'cargar', paradigma:p, ajustes:{inicio:'trigger', tecla_trigger:'s', teclas_respuesta:'12', simular:false}})", PARADIGMA)
        expect(paciente.locator("#instr")).to_have_text(PARADIGMA["instrucciones"])
        expect(paciente.locator("#bienvenida")).to_be_hidden()
        expect(paciente.locator("#bFS")).to_be_visible()
        assert paciente.evaluate("document.fullscreenElement === null")
        paciente.screenshot(path=str(OUT / "instrucciones.png"))

        # Denegar la API no debe fallar en silencio ni comenzar una corrida.
        paciente.evaluate("""() => {
            window.fullscreenReal = document.documentElement.requestFullscreen;
            document.documentElement.requestFullscreen = () => Promise.reject(new Error('Prueba de permiso'));
        }""")
        paciente.click("#bFS")
        expect(paciente.locator("#errorPantalla")).to_be_visible()
        assert paciente.evaluate("estado === 'listo' && triggers.length === 0")
        paciente.evaluate("() => { document.documentElement.requestFullscreen = window.fullscreenReal; }")

        # Sin preparar, Tab y Espacio operan el botón de pantalla completa; no inician la tarea.
        paciente.evaluate("document.activeElement?.blur()")
        for _ in range(8):
            paciente.keyboard.press("Tab")
            if paciente.evaluate("document.activeElement.id === 'bFS'"): break
        paciente.keyboard.press("Space")
        paciente.wait_for_function("document.fullscreenElement !== null")
        expect(paciente.locator("#aviso")).to_be_hidden()
        assert paciente.evaluate("estado === 'listo' && triggers.length === 0")
        paciente.evaluate("document.exitFullscreen()")
        expect(paciente.locator("#aviso")).to_be_visible()
        consola.evaluate("enviar({t:'armar'})")
        paciente.wait_for_function("estado === 'armado'")

        paciente.keyboard.press("s")
        paciente.wait_for_function("estado === 'corriendo'")
        expect(paciente.locator("#aviso")).to_be_hidden()
        expect(paciente.locator("#cabecera")).to_be_hidden()
        expect(paciente.locator("#grande")).to_have_text("A")
        paciente.keyboard.press("1")
        paciente.screenshot(path=str(OUT / "estimulo.png"))
        paciente.wait_for_function("estado === 'terminado'")
        result = paciente.evaluate("resultados()")
        assert [e["condicion"] for e in result["eventos"]] == ["reposo", "palabras", "reposo"]
        assert [e["programado"] for e in result["eventos"]] == [0, 0.4, 1.6]
        assert len(result["triggers"]) == 1
        assert [r["tecla"] for r in result["respuestas"]] == ["1"]
        (OUT / "corrida-sintetica.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))

        consola.evaluate("enviar({t:'ajustes', ajustes:{cuadricula:true}})")
        expect(paciente.locator("#calib")).to_be_visible()
        expect(paciente.locator("#aviso")).to_be_hidden()
        consola.evaluate("enviar({t:'ajustes', ajustes:{cuadricula:false}})")
        consola.close()
        expect(paciente.locator("#abrirConsola")).to_be_visible()
        expect(paciente.locator("#estadoConexion")).to_have_text("Abre esta pantalla desde la consola")
        assert not errors, errors
        browser.close()
    print("OK: preparación adaptable, apertura desde consola, fullscreen explícito y denegado, teclado, estímulos, resultados y desconexión.")
finally:
    server.shutdown()
    server.server_close()
