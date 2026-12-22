"""Inicio por Espacio desde consola y paciente, con una tarea sintética breve.

Uso: python pruebas/prueba_espacio.py [carpeta_salida]
Espacio inicia siempre: lista, preparada (aunque espere el trigger) o terminada.
Sólo se ignora al escribir en un campo o, si la tarea no está preparada, sobre un
control al que se llegó con Tab. No usa casos clínicos ni el servidor de análisis.
"""
from datetime import datetime
import functools
import http.server
import json
from pathlib import Path
import sys
import threading

from playwright.sync_api import expect, sync_playwright
from navegador import abrir


APP = Path(__file__).resolve().parents[1] / "app"
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/elocuente-espacio").resolve()
OUT.mkdir(parents=True, exist_ok=True)
PARADIGMA = {
    "id": "prueba_espacio", "nombre": "Prueba de Espacio", "instrucciones": "Espera la indicación.",
    "secuencia": [
        {"condicion": "reposo", "duracion": 0.2, "estimulo": {"clase": "fijacion"}},
        {"condicion": "palabras", "duracion": 0.8, "estimulo": {"clase": "letra", "texto": "A"}},
        {"condicion": "reposo", "duracion": 0.2, "estimulo": {"clase": "fijacion"}},
    ],
}


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("localhost", 0), functools.partial(Handler, directory=str(APP)))
threading.Thread(target=server.serve_forever, daemon=True).start()
casos, errores = [], []
try:
    with sync_playwright() as p:
        browser = abrir(p)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, screen={"width": 1920, "height": 1080})
        # El popup headless toma su tamaño como screen; conservar la distinción ventana/monitor.
        ctx.add_init_script("""Object.defineProperties(screen, {
            width: {get: () => 1920}, height: {get: () => 1080}
        });""")
        ctx.on("page", lambda page: page.on("pageerror", lambda error: errores.append(str(error))))
        consola = ctx.new_page()
        consola.goto(f"http://localhost:{server.server_port}/index.html")
        # Mantener visible la portada durante la preparación de este caso de prueba.
        consola.evaluate("document.querySelector('#splash').style.animation = 'none'")
        consola.wait_for_function("document.querySelectorAll('#lista button').length > 0")
        consola.evaluate("""p => {
            propios = [p]; seleccionarParadigma(p.id);
            ponerAjustes({sujeto:'prueba', tr:2, inicio:'trigger', tecla_trigger:'s', teclas_respuesta:'12', simular:false});
        }""", PARADIGMA)
        with ctx.expect_page() as popup:
            # Abrir detrás del splash permite comprobar que su tecla de omisión se consume.
            consola.evaluate("document.getElementById('bAbrir').click()")
        paciente = popup.value
        paciente.wait_for_load_state()
        paciente.wait_for_function("estado === 'listo'")
        consola.wait_for_function("conectada && ultimoEstado?.estado === 'listo'")

        def enfocar_cuerpo(pagina):
            pagina.evaluate("document.activeElement?.blur()")

        def sin_inicio(estado_esperado="listo"):
            paciente.evaluate("() => new Promise(ok => requestAnimationFrame(() => requestAnimationFrame(ok)))")
            assert paciente.evaluate("estado") == estado_esperado
            assert paciente.evaluate("triggers.length") == 0

        def cargar(modo="trigger"):
            consola.evaluate("""modo => {
                ponerAjustes({inicio:modo, simular:false}); cargarEnPantalla();
            }""", modo)
            paciente.wait_for_function("estado === 'listo'")
            consola.wait_for_function("ultimoEstado?.estado === 'listo'")
            for pagina in (consola, paciente):
                enfocar_cuerpo(pagina)

        def enfocar_con_tab(pagina, selector):
            # El elemento auxiliar sólo fija un punto de partida para una pulsación Tab real.
            pagina.evaluate("""selector => {
                const anterior = document.createElement('button'); anterior.id = 'antesPrueba';
                document.querySelector(selector).before(anterior); anterior.focus();
            }""", selector)
            pagina.keyboard.press("Tab")
            assert pagina.evaluate("selector => document.activeElement === document.querySelector(selector)", selector)
            pagina.evaluate("document.getElementById('antesPrueba').remove()")

        def terminar(nombre, origen="manual_espacio", marca=None):
            paciente.wait_for_function("estado === 'terminado'")
            resultado = paciente.evaluate("resultados()")
            assert [e["condicion"] for e in resultado["eventos"]] == ["reposo", "palabras", "reposo"]
            assert [e["programado"] for e in resultado["eventos"]] == [0, 0.2, 1]
            assert len(resultado["triggers"]) == 1
            assert resultado["triggers"][0] == {"t": 0, "origen": origen}
            if marca is not None:
                inicio = datetime.fromisoformat(resultado["inicio_epoca"].replace("Z", "+00:00")).timestamp() * 1000
                assert abs(inicio - marca) < 2, "El inicio debe conservar la marca temporal de la pulsación"
            casos.append(nombre)
            return resultado

        consola.bring_to_front()
        enfocar_cuerpo(consola)
        consola.keyboard.press("Space")
        expect(consola.locator("#splash")).to_have_count(0)
        sin_inicio()
        casos.append("Omitir el splash no inicia la tarea")

        for pagina in (consola, paciente):
            pagina.evaluate("""() => {
                window.espaciosPrueba = [];
                window.addEventListener('keydown', e => {
                    if (e.key === ' ' && !e.repeat) espaciosPrueba.push(performance.timeOrigin + e.timeStamp);
                }, true);
            }""")

        # Un clic real deja el foco disponible. Un segundo evento no reinicia el reloj.
        consola.click("#bAbrir")
        assert consola.evaluate("document.activeElement.id !== 'bAbrir'")
        consola.bring_to_front()
        consola.keyboard.down("Space")
        marca = consola.evaluate("espaciosPrueba.at(-1)")
        consola.keyboard.down("Space")  # repeat=true
        consola.keyboard.up("Space")
        paciente.wait_for_function("estado === 'corriendo'")
        paciente.keyboard.press("Space")
        terminar("Lista: Espacio en consola tras clic en Abrir; repetición y doble evento", marca=marca)

        cargar()
        paciente.bring_to_front()
        paciente.click("#bFS")
        paciente.wait_for_function("document.fullscreenElement !== null")
        assert paciente.evaluate("document.activeElement.id !== 'bFS'")
        paciente.keyboard.press("Space")
        marca = paciente.evaluate("espaciosPrueba.at(-1)")
        terminar("Lista: Espacio en paciente tras fullscreen con ratón", marca=marca)
        paciente.evaluate("document.exitFullscreen()")

        # Tab y Espacio siguen operando los botones y no se convierten en un inicio global.
        cargar()
        enfocar_con_tab(consola, "#bAbrir")
        consola.keyboard.press("Space")
        sin_inicio()
        assert consola.evaluate("document.activeElement.id === 'bAbrir'")
        enfocar_con_tab(paciente, "#bFS")
        paciente.keyboard.press("Space")
        paciente.wait_for_function("document.fullscreenElement !== null")
        sin_inicio()
        paciente.evaluate("document.exitFullscreen()")
        casos.append("Tab + Espacio abre y activa fullscreen sin iniciar")

        # Campos y controles, incluso edición enriquecida, no reciben el atajo de inicio.
        for nombre, pagina in (("consola", consola), ("paciente", paciente)):
            pagina.evaluate("""() => {
                const zona = document.createElement('div'); zona.id = 'edicionPrueba';
                zona.innerHTML = '<input id="entradaPrueba"><textarea id="textoPrueba"></textarea>' +
                    '<select id="selectorPrueba"><option>Uno</option><option>Dos</option></select>' +
                    '<div contenteditable="true" id="editablePrueba">Texto</div>' +
                    '<button id="botonPrueba" type="button">Control</button>';
                document.body.append(zona);
            }""")
            # La pantalla del paciente no tiene campos de edición, sólo botones.
            for selector in ("#entradaPrueba", "#textoPrueba", "#selectorPrueba", "#editablePrueba", "#botonPrueba") if nombre == "consola" else ("#botonPrueba",):
                pagina.locator(selector).focus()
                pagina.keyboard.press("Space")
                sin_inicio()
            pagina.evaluate("document.getElementById('edicionPrueba').remove()")
            enfocar_cuerpo(pagina)
            for combinacion in ("Shift+Space", "Control+Space", "Alt+Space", "Meta+Space"):
                pagina.keyboard.press(combinacion)
                sin_inicio()
            pagina.evaluate("document.body.dispatchEvent(new KeyboardEvent('keydown', {key:' ', repeat:true, bubbles:true}))")
            sin_inicio()
            pagina.evaluate("window.addEventListener('keydown', e => e.preventDefault(), {capture:true, once:true})")
            pagina.keyboard.press("Space")
            sin_inicio()
            casos.append(nombre + ": controles, edición, modificadores, repetición y evento consumido")

        # Preparada y esperando el trigger: Espacio la inicia desde cualquiera de las dos ventanas.
        cargar()
        enfocar_con_tab(consola, "#bArmar")
        consola.keyboard.press("Space")
        paciente.wait_for_function("estado === 'armado'")
        sin_inicio("armado")
        consola.keyboard.press("Space")  # con el foco todavía en «Preparar»
        marca = consola.evaluate("espaciosPrueba.at(-1)")
        terminar("Armada/trigger: Espacio desde consola aunque el foco siga en Preparar", marca=marca)
        cargar()
        consola.click("#bArmar")
        paciente.wait_for_function("estado === 'armado'")
        enfocar_con_tab(paciente, "#bFS")
        paciente.keyboard.press("Space")
        marca = paciente.evaluate("espaciosPrueba.at(-1)")
        terminar("Armada/trigger: Espacio desde paciente aunque un botón tenga el foco", marca=marca)
        assert paciente.evaluate("document.fullscreenElement === null")
        enfocar_cuerpo(consola)
        consola.wait_for_function("ultimoEstado?.estado === 'terminado'")
        consola.keyboard.press("Space")
        paciente.wait_for_function("estado === 'corriendo'")
        terminar("Terminada: Espacio inicia otra corrida limpia")

        cargar()
        consola.click("#bArmar")
        paciente.wait_for_function("estado === 'armado'")
        paciente.keyboard.press("s")
        terminar("Armada/trigger: el pulso sigue iniciando solo", origen="teclado")

        # Con pulsos simulados, el inicio a mano ocupa el lugar del primero y no se duplica.
        consola.evaluate("ponerAjustes({inicio:'trigger', simular:true, tr:0.4}); cargarEnPantalla(); enviar({t:'armar'})")
        paciente.wait_for_function("estado === 'armado'")
        consola.wait_for_function("ultimoEstado?.estado === 'armado'")
        consola.keyboard.press("Space")
        paciente.wait_for_function("estado === 'terminado'")
        t = [x["t"] for x in paciente.evaluate("resultados().triggers")]
        assert len(t) == 3 and t[0] == 0 and abs(t[1] - 0.4) < 0.06 and abs(t[2] - 0.8) < 0.06, t
        casos.append("Simulación: Espacio no duplica el primer pulso")
        consola.evaluate("ponerAjustes({tr:2, simular:false})")

        for nombre, pagina in (("consola", consola), ("paciente", paciente)):
            cargar("manual")
            consola.click("#bArmar")
            paciente.wait_for_function("estado === 'armado'")
            assert consola.evaluate("document.activeElement.id !== 'bArmar'")
            pagina.keyboard.press("Space")
            marca = pagina.evaluate("espaciosPrueba.at(-1)")
            terminar("Armada/manual: Espacio desde " + nombre, marca=marca)

        cargar("manual")
        enfocar_con_tab(consola, "#bArmar")
        consola.keyboard.press("Space")
        paciente.wait_for_function("estado === 'armado'")
        sin_inicio("armado")
        casos.append("Preparar con teclado en modo manual sólo arma la tarea")
        enfocar_con_tab(consola, "#bManual")
        consola.keyboard.press("Space")
        terminar("Preparada: Espacio sobre Iniciar ya inicia una sola vez")

        cargar()
        consola.close()
        expect(paciente.locator("#estadoConexion")).to_have_text("Abre esta pantalla desde la consola")
        enfocar_cuerpo(paciente)
        paciente.keyboard.press("Space")
        sin_inicio()
        casos.append("Sin consola conectada, Espacio no inicia")
        assert not errores, errores
        browser.close()
    (OUT / "prueba-espacio.json").write_text(json.dumps({"casos": casos, "errores": errores}, ensure_ascii=False, indent=2))
    print(f"OK: {len(casos)} casos de Espacio, foco y sincronización.")
finally:
    server.shutdown()
    server.server_close()
