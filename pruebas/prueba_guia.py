#!/usr/bin/env python3
"""El recorrido de una sesión: siempre hay un paso que sigue, uno solo, y se llega al final pulsando ese botón."""
import functools, http.server, json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from navegador import abrir

APP = Path(__file__).resolve().parents[1] / "app"
fallos, errores = [], []
def revisar(nombre, bien, detalle=""):
    print(("OK    " if bien else "FALLA ") + nombre + ("" if bien else f"  → {detalle}")); bien or fallos.append(nombre)

class Mudo(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Mudo, directory=str(APP)))
threading.Thread(target=srv.serve_forever, daemon=True).start()

def tarea(i, nombre):
    return {"id": f"propio_g{i}", "nombre": nombre, "descripcion": "", "instrucciones": "Piensa la palabra.", "clinico": {"dominio": "lenguaje", "regiones": []}, "secuencia": [
        {"condicion": "tarea", "duracion": 1, "estimulo": {"clase": "texto", "texto": "YA"}}, {"condicion": "reposo", "duracion": 1, "estimulo": {"clase": "fijacion"}}]}
CON_BOTONES = {**tarea(3, "Lenguaje · rimas"), "secuencia": [{"condicion": "tarea", "duracion": 1.6, "estimulo": {"clase": "secuencia", "cada": 0.8, "items": ["A1", "B2"], "correctas": [1, 2]}}]}

with sync_playwright() as p:
    ctx = abrir(p).new_context(viewport={"width": 1440, "height": 820})
    ctx.add_init_script("try { sessionStorage.setItem('pf_splash', '1'); } catch (e) { /* página en blanco */ }")  # sin portada: mientras corre se queda con la primera tecla
    ctx.on("page", lambda pg: pg.on("pageerror", lambda e: errores.append(str(e))))
    c = ctx.new_page(); c.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
    c.wait_for_function("document.querySelectorAll('#lista button').length > 0"); c.evaluate("document.querySelector('#splash')?.remove()")
    ver = lambda *ids: [i for i in ids if c.is_visible("#" + i)]
    destacados = lambda: c.evaluate("[...document.querySelectorAll('#barra .prim')].filter(b => b.checkVisibility()).map(b => b.id)")
    fase = lambda: c.get_attribute("body", "data-fase")
    sigue = lambda: c.inner_text("#bSiguiente") if c.is_visible("#bSiguiente") else ""

    rincon = lambda: c.evaluate("(() => { const p = document.querySelector('.pie'), r = p.getBoundingClientRect(); return [r.height, r.top, +getComputedStyle(p).getPropertyValue('--avance')] })()")

    # ---- al abrir ----
    revisar("Abre en la sesión con un solo botón destacado y encendido", c.get_attribute("body", "data-modo") == "sesion" and destacados() == ["bSiguiente"] and c.is_enabled("#bSiguiente"), destacados())
    revisar("El editor y los ajustes no estorban", ver("editor", "pEditor", "bNuevo", "bEliminar", "ajustes", "aTr") == [], ver("editor", "pEditor", "bNuevo", "bEliminar", "ajustes", "aTr"))
    revisar("TR, dinámicas y duración están a la vista", all(c.is_visible(x) for x in ("#cTr", "#cDin", "#cDur")) and c.inner_text("#cTr") == "2 s", c.inner_text("#philips"))
    nombres = c.evaluate("[...document.querySelectorAll('#lista button.par')].filter(b => b.checkVisibility()).map(b => b.textContent)")
    revisar("La lista agrupa y no repite el prefijo ni «(20/20)»", "Mano derecha" in nombres and not any("·" in n or "20/20" in n for n in nombres), nombres)

    ruedas = c.evaluate("""() => Object.fromEntries(['motor', 'lenguaje', 'visual'].map((d) => [d, ['a', 'b', 'c', 'd', 'e', 'f'].map((x, i, l) => PF.colorCondicion(x, l, d))]))""")
    revisar("Una tarea no toma el color de otro dominio y sus condiciones no se repiten", all(len(set(r)) == 6 and not {ruedas[o][0] for o in ruedas if o != d} & set(r[:4]) for d, r in ruedas.items()), ruedas)

    # ---- ajustes y paradigmas ----
    c.click("#irAjustes"); revisar("Ajustes se abre sin tapar la vista del paciente", c.is_visible("#aTr") and c.is_visible("#vista") and not c.is_visible("#philips"))
    c.fill("#aTr", "1"); c.dispatch_event("#aTr", "change"); c.click("#bFinAjustes")
    revisar("Al cerrarlos el TR nuevo ya cuenta", c.inner_text("#cTr") == "1 s" and c.is_visible("#cDin"), c.inner_text("#cTr"))
    c.click("#irEditor"); revisar("Paradigmas muestra el editor y quita la corrida", c.is_visible("#bNuevo") and not c.is_visible("#barra"))
    c.click("#bUsar"); revisar("«Usar en la sesión» regresa", c.get_attribute("body", "data-modo") == "sesion")

    # ---- el recorrido con paciente ----
    c.evaluate("""l => { propios = l; ponerAjustes({equipo:'teclado', tr:1, inicio:'trigger', tecla_trigger:'s', teclas_respuesta:'1234', simular:false, sujeto:'G1'});
      Rutina.cerrar(); cargarRutina({nombre:'Rutina del caso', tr:1, avance:{}, tareas:[{id:l[0].id, nombre:l[0].nombre, corridas:1}, {id:l[1].id, nombre:l[1].nombre, corridas:1}]}); }""", [CON_BOTONES, tarea(2, "Lenguaje · verbos")])
    c.fill("#aSujeto", "G1"); c.dispatch_event("#aSujeto", "change")
    vistos = [sigue()]
    with ctx.expect_page() as pp: c.click("#bSiguiente")
    q = pp.value; q.wait_for_function("estado === 'listo'"); c.bring_to_front(); c.wait_for_function("conectada && ultimoEstado?.estado === 'listo'")
    vistos.append(sigue()); c.click("#bSiguiente"); q.wait_for_function("!document.querySelector('#figura').hidden")
    revisar("Con la F en pantalla sólo se contesta la pregunta", c.is_visible("#pregunta") and destacados() == [] and not c.is_visible("#philips") and "F" in c.inner_text("#vista"), destacados())
    c.click('#loVe [data-h="0"][data-v="0"]'); revisar("Si la ve bien se cierra sola", c.is_hidden("#pregunta"))
    vistos.append(sigue()); c.click("#bSiguiente"); c.keyboard.press("Digit1"); c.keyboard.press("Digit2"); c.click("#pCerrar"); c.wait_for_timeout(300)
    vistos.append(sigue()); c.click("#bSiguiente"); c.evaluate("() => { for (let i = 0; i < 6; i++) anotarPrueba({tipo:'trigger'}, 1e12 + i * 1000); }"); c.click("#pCerrar"); c.wait_for_timeout(300)
    vistos.append(sigue())
    revisar("Pide las cosas en el orden en que se hacen", [x.split(" ")[0] for x in vistos] == ["Abrir", "Mostrar", "Probar", "Probar", "Ya"] and "botones" in vistos[2] and "trigger" in vistos[3], vistos)
    revisar("En ningún paso hay dos botones destacados", destacados() == ["bSiguiente"], destacados())
    antes = rincon(); c.click("#bSiguiente"); q.wait_for_function("estado === 'armado'"); c.wait_for_function("ultimoEstado.estado === 'armado'")
    espera = rincon(); revisar("Confirmar la secuencia también la prepara", fase() == "espera" and ver("bSiguiente", "bArmar", "bManual", "bDetener", "bRepetir") == ["bManual", "bDetener"] and c.inner_text("#bDetener") == "Cancelar", ver("bSiguiente", "bArmar", "bManual", "bDetener", "bRepetir"))
    c.evaluate("() => { for (let i = 0; i < 2; i++) setTimeout(() => enviar({t:'entrada', entrada:{tipo:'trigger'}, epoca: performance.timeOrigin + performance.now()}), i * 1000); }")
    c.wait_for_function("ultimoEstado.estado === 'corriendo' && document.body.dataset.fase === 'corriendo'")
    quedan = c.evaluate("[...document.querySelectorAll('#centro button, #derecha button, #barra button')].filter(b => b.checkVisibility() && !b.disabled).map(b => b.id)")
    revisar("Corriendo sólo queda «Detener»", quedan == ["bDetener"], quedan)
    corre = rincon(); c.wait_for_timeout(500); luego = rincon()
    revisar("El rincón de Elo mide lo mismo antes, en la espera y corriendo", antes[:2] == espera[:2] == corre[:2], [antes, espera, corre])
    revisar("Su línea avanza con la corrida", 0 <= corre[2] < luego[2] <= 1, [corre, luego])
    revisar("Corriendo se ven reloj, triggers y vista, no la lista de antes", c.is_visible("#vTiempo") and c.is_visible("#vTrig") and c.is_visible("#vista") and not c.is_visible("#antes"))

    # ---- cierre ----
    c.wait_for_function("ultimoEstado.estado === 'terminado' && !$('descargas').hidden")
    revisar("Al terminar propone la que sigue por su nombre", fase() == "fin" and destacados() == ["bSiguiente"] and sigue() == "Seguir: verbos", sigue())
    revisar("Pregunta si hizo la tarea y guarda los archivos plegados", c.is_visible('[data-hizo="si"]') and c.locator("#descargas a[download]").count() >= 4 and not c.locator("#descargas a[download]").first.is_visible())
    c.click('[data-hizo="si"]'); c.click("#bSiguiente"); q.wait_for_function("estado === 'listo' && par.id === 'propio_g2'")
    revisar("La siguiente no vuelve a pedir lo que ya se hizo", fase() == "preparar" and sigue() == "Ya está, preparar", sigue())
    c.click("#bSiguiente"); c.wait_for_function("ultimoEstado.estado === 'armado'"); c.click("#bDetener"); c.wait_for_function("ultimoEstado.estado !== 'armado'")
    revisar("Cancelar la espera no deja una corrida ni un cierre", fase() == "preparar" and len(json.loads(c.evaluate("localStorage.getItem('pf_corridas')"))) == 1, fase())

    # ---- otro participante ----
    c.click("#bOtro"); c.wait_for_function("ultimoEstado.estado === 'listo'")
    e = {x["id"]: x["estado"] for x in c.evaluate("puntosRevision().map(({id, estado}) => ({id, estado}))")}
    revisar("«Otro» limpia el código, regresa a la primera tarea y pide orientación y botones", c.input_value("#aSujeto") == "" and c.evaluate("actual().id") == "propio_g3" and e["orientacion"] == e["botones"] == "falta" and e["trigger"] == "ok", e)
    revisar("El avance del anterior se conserva", c.evaluate("Rutina.hechas(Rutina.leer(), 'propio_g3', 'G1')") == 1 and c.evaluate("Rutina.hechas(Rutina.leer(), 'propio_g3', '')") == 0)

    # ---- practicar ----
    c.check("#aSimular"); c.wait_for_function("ultimoEstado.estado === 'listo'")
    revisar("Para practicar basta con «Preparar»", destacados() == ["bArmar"] and "practicar" in c.inner_text("#estadoTxt"), [destacados(), c.inner_text("#estadoTxt")])
    c.click("#bArmar"); c.wait_for_function("ultimoEstado.estado === 'terminado' && !$('descargas').hidden", timeout=15000)
    revisar("Una práctica no cuenta como hecha", c.evaluate("Rutina.hechas(Rutina.leer(), 'propio_g3', '')") == 0)

    # ---- pantalla chica ----
    c.set_viewport_size({"width": 1000, "height": 620}); c.wait_for_timeout(200)
    fuera = c.evaluate("[...document.querySelectorAll('header button, header a, #barra button, #barra .donde')].filter(b => b.checkVisibility()).filter(b => { const r = b.getBoundingClientRect(); return r.right > innerWidth + 1 || r.bottom > innerHeight + 1 || r.left < 0; }).map(b => b.id || b.textContent)")
    revisar("A 1000 × 620 el botón principal y las secciones caben", fuera == [], fuera)

    # ---- Resultados: la lista de lo que falta ----
    r = ctx.new_page(); r.set_viewport_size({"width": 1440, "height": 820}); r.goto(f"http://127.0.0.1:{srv.server_port}/analisis.html"); r.wait_for_selector("#pendientes > div")
    falta = lambda: r.locator("#pendientes .falta").count(); n = falta(); lleno = lambda: r.evaluate("+getComputedStyle(document.querySelector('.pie')).getPropertyValue('--avance')")
    revisar("Resultados cuenta lo que falta", n >= 3 and str(n) in r.inner_text("#tit") and r.is_disabled("#bAnalizar"), r.inner_text("#tit"))
    r.click('#pendientes button[aria-label="Agregar: Difusión"]'); revisar("Cada renglón lleva a donde se pone, aunque esté plegado", r.evaluate("document.activeElement.closest('[data-rol]')?.dataset.rol") == "dwi" and r.locator("#masSeries").get_attribute("open") is not None)
    a = lleno(); r.set_input_files('[data-rol=t1] input[data-k=arch]', {"name": "t1.nii.gz", "mimeType": "application/gzip", "buffer": b"x"})
    revisar("Al elegir el T1 se palomea y la línea avanza", falta() == n - 1 and lleno() > a and "1 archivo" in r.inner_text("#pendientes .ok"), [falta(), a, lleno()])

revisar("Sin errores de JavaScript", not errores, errores)
print(f"\n{'TODO BIEN' if not fallos else 'FALLARON ' + str(len(fallos))}"); sys.exit(bool(fallos))
