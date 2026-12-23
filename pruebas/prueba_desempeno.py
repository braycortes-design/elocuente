"""Desempeño con botonera, revisión antes del paciente y triggers contra dinámicas.

Uso: python pruebas/prueba_desempeno.py [carpeta_app] [carpeta_capturas]
"""
import functools, http.server, json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from navegador import abrir

APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "app"
CAP = Path(sys.argv[2]) if len(sys.argv) > 2 else None


class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(APP)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
fallos, errores = [], []


def revisar(nombre, bien, dato=""):
    print(("OK    " if bien else "FALLA ") + nombre + ("" if bien else f"  [{dato}]"))
    if not bien: fallos.append(nombre)


def foto(pagina, nombre):
    if CAP: pagina.screenshot(path=str(CAP / nombre))


with sync_playwright() as p:
    ctx = abrir(p).new_context(viewport={"width": 1440, "height": 1000})
    ctx.add_init_script("try { sessionStorage.setItem('pf_splash', '1'); } catch (e) { /* página en blanco */ }")  # sin portada: mientras corre se queda con la primera tecla
    ctx.on("page", lambda pg: pg.on("pageerror", lambda e: errores.append(str(e))))
    c = ctx.new_page(); c.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
    c.wait_for_function("document.querySelectorAll('#lista button').length > 0")
    c.evaluate("document.querySelector('#splash')?.remove()"); c.keyboard.press("Escape")

    # ---- cálculo ----
    E = "(n) => Array.from({length: n}, (_, i) => ({onset: i * 4, fin: (i + 1) * 4, condicion: i % 2 ? 'b' : 'a', correcta: i % 2 + 1}))"
    d = c.evaluate(f"""() => {{ const e = ({E})(5); e[4].correcta = 0;
      return PF.desempeno(e, [{{t: 1, boton: 1}}, {{t: 1.5, boton: 2}}, {{t: 5, boton: 1}}, {{t: 12.05, boton: 1}}, {{t: 17, boton: 2}}], 18); }}""")
    r = [x["resultado"] for x in d["ensayo"]]
    revisar("Cuenta la primera respuesta, omitidos, tardíos y los que no se califican", r == ["acierto", "error", "acierto", "omitida", "sin_calificar"], r)
    revisar("Tiempo de reacción y totales", d["rt_mediana"] == 1.0 and d["aciertos"] == 2 and d["calificados"] == 3 and d["ensayo"][2]["rt"] == 4.05, d)
    a = c.evaluate(f"""() => {{ const e = ({E})(12), t = (f) => e.map((x, i) => ({{t: x.onset + 1, boton: f(x, i)}}));
      return [PF.desempeno(e, t((x) => x.correcta).slice(0, 8), 48).aviso, PF.desempeno(e, t(() => 2)).aviso, PF.desempeno(e, t((x, i) => i % 4 < 2 ? x.correcta : 3 - x.correcta)).aviso, PF.desempeno(e, t((x) => x.correcta)).aviso, PF.desempeno(e, [], 5).ensayo.length]; }}""")
    revisar("Avisa si deja de contestar, si repite el botón y si adivina; calla si va bien", "3 sin contestar" in a[0] and "mismo botón" in a[1] and "adivinara" in a[2] and a[3] == "" and a[4] == 1, a)
    pul = c.evaluate("""() => { const R = (t, o = {}) => { const x = PF.compararPulsos({ajustes: {tr: o.tr || 2}, duracion_programada: 20, triggers: [...(o.m ? [{t: 0, origen: 'manual_espacio'}] : []), ...t.map((t) => ({t, origen: 'teclado'}))]}); return [x.bien, x.n, x.esperados, x.texto]; };
      const s = Array.from({length: 10}, (_, i) => i * 2);
      return [R(s), R(s.slice(0, 9)), R(s.filter((x) => x !== 8)), R([], {m: 1}), R(s.slice(1), {m: 1}), R(Array.from({length: 200}, (_, i) => i * .1)), R(s, {tr: 2.5})]; }""")
    revisar("Triggers completos, faltantes, perdidos, ninguno, inicio manual, uno por corte y TR distinto",
            [x[0] for x in pul] == [True, False, False, False, True, False, False] and "2 s tarde" in pul[1][3] and "perdió 1" in pul[2][3] and "por corte" in pul[5][3], pul)

    # ---- tarea corta con botones ----
    par = {"id": "propio_d", "nombre": "Botones", "descripcion": "", "instrucciones": "x", "secuencia": [
        {"condicion": "tarea", "duracion": 4.8, "estimulo": {"clase": "secuencia", "cada": 0.8, "items": ["A1", "B2", "C1", "D", "E", "F"], "correctas": [1, 2, 1, 2, 1, 2]}}]}
    c.evaluate("p => { propios = [p]; ponerAjustes({equipo:'lumina', tr:0.8, inicio:'trigger', simular:true, sujeto:''}); seleccionarParadigma(p.id); }", par)
    est = lambda: {x["id"]: x["estado"] for x in c.evaluate("puntosRevision().map(({id, estado}) => ({id, estado}))")}
    e = est(); revisar("Al abrir falta todo lo que importa", e == {"pantalla": "falta", "orientacion": "falta", "botones": "falta", "trigger": "falta", "dinamicas": "falta", "audio": "na", "codigo": "aviso"}, e)
    with ctx.expect_page() as pp: c.evaluate("$('bAbrir').click()")
    q = pp.value; q.wait_for_function("estado === 'listo'"); c.bring_to_front(); c.wait_for_function("conectada && ultimoEstado")
    foto(c, "revision_1.png")
    c.click('#rLista [data-id="trigger"]'); revisar("Apaga la simulación desde la revisión", c.evaluate("!$('aSimular').checked"))
    c.click('#rLista [data-id="dinamicas"]')
    c.click('#rLista [data-id="orientacion"]'); q.wait_for_function("!document.querySelector('#figura').hidden")
    c.evaluate("document.activeElement?.blur()"); c.keyboard.press("Space"); q.wait_for_timeout(200)
    revisar("Mientras se pregunta por la F, Espacio no inicia", q.evaluate("estado") == "listo")
    c.click('#loVe [data-h="1"][data-v="0"]'); c.click("#bFinOrientar"); c.wait_for_function("$('pregunta').hidden")
    c.click('#rLista [data-id="botones"]')
    c.keyboard.press("Digit1"); c.keyboard.press("Digit7")
    c.evaluate("() => { for (let i = 0; i < 6; i++) anotarPrueba({tipo:'trigger'}, 1e12 + i * 800); }")
    c.click("#pCerrar"); c.wait_for_timeout(300)  # el cuadro avisa que cerró un momento después
    revisar("Lo hecho queda con palomita y sin botón", c.locator("#rLista .ok").count() >= 4 and c.locator('#rLista [data-id="botones"]').count() == 0, c.inner_text("#rLista"))
    e = est(); revisar("Orientación, botones, trigger y dinámicas quedan listos", all(e[k] == "ok" for k in ("orientacion", "botones", "trigger", "dinamicas")), e)
    foto(c, "revision_2.png")
    c.evaluate("() => { $('aSujeto').value = 'P02'; $('aSujeto').dispatchEvent(new Event('change')); }"); e = est()
    revisar("Con otro participante se piden de nuevo orientación y botones, no el trigger", e["orientacion"] == e["botones"] == "falta" and e["trigger"] == "ok" and e["codigo"] == "ok", e)

    q.wait_for_function("estado === 'listo'"); c.click("#bArmar"); q.wait_for_function("estado === 'armado'")
    pulso = "() => { const t0 = performance.timeOrigin + performance.now(); for (let i = 0; i < 6; i++) setTimeout(() => enviar({t:'entrada', entrada:{tipo:'trigger'}, epoca: performance.timeOrigin + performance.now()}), i * 800); }"
    c.evaluate(pulso)
    for k, tecla in ((0, "Digit1"), (1, "Digit7"), (2, "Digit2")):  # acierto izq., acierto der., error
        q.wait_for_function(f"itemMostrado === {k}"); q.wait_for_timeout(300); c.keyboard.press(tecla)
    q.wait_for_function("t0 && (performance.now() - t0) > 4300"); c.wait_for_timeout(300)
    revisar("En vivo: marcas, resumen y aviso", c.locator("#desemp .marcas .acierto").count() == 2 and c.locator("#desemp .marcas .error").count() == 1 and c.locator("#desemp .marcas .omitida").count() == 2, c.inner_text("#desemp"))
    foto(c, "vivo.png")
    c.wait_for_function("ultimoEstado.estado === 'terminado' && !$('descargas').hidden")
    r = json.loads(c.evaluate("localStorage.getItem('pf_ultima_corrida')"))
    dd = r["desempeno"]; revisar("Resultados: 2 aciertos, 1 error, 3 omitidos", (dd["aciertos"], dd["errores"], dd["omitidos"]) == (2, 1, 3), dd)
    links = c.eval_on_selector_all("#descargas a[download]", "l => l.map(a => a.download)")
    revisar("Guarda desempeno.tsv y la revisión previa", any(x.endswith("desempeno.tsv") for x in links) and len(r["revision_previa"]) == 7, links)
    t = c.inner_text("#descargas"); revisar("Dice cuántos triggers llegaron", "6 triggers de 6" in t, t)
    c.click('[data-hizo="parcial"]'); foto(c, "cierre.png")
    u = json.loads(c.evaluate("localStorage.getItem('pf_corridas')"))
    revisar("Si hizo la tarea queda en la lista de análisis", u[0]["hizo_tarea"] == "parcial" and "2 de 3 aciertos" in u[0]["desempeno"], u[0])
    c.evaluate("$('bDetener').click()"); c.wait_for_timeout(300)
    revisar("Detener después de terminar no duplica la corrida", len(json.loads(c.evaluate("localStorage.getItem('pf_corridas')"))) == len(u))
    revisar("Avisa si se repite el número de corrida", est()["codigo"] == "aviso")
    an = ctx.new_page(); an.goto(f"http://127.0.0.1:{srv.server_port}/analisis.html"); an.wait_for_selector("#corridas .serie")
    revisar("El análisis muestra el desempeño", "2 de 3 aciertos" in an.inner_text("#corridas"), an.inner_text("#corridas")); an.close()

    # ---- editor y tarea clínica ----
    c.evaluate("() => { irModo('editor'); cambiarPestana('editor'); montarEditor(); }")
    s = c.locator('select[aria-label="Botón correcto de D"]'); s.select_option("0")
    revisar("El editor cambia el botón correcto", c.evaluate("actual().secuencia[0].estimulo.correctas") == [1, 2, 1, 0, 1, 2])
    c.locator(".item button").first.click()
    revisar("Quitar un elemento quita su clave", c.evaluate("[actual().secuencia[0].estimulo.items.length, actual().secuencia[0].estimulo.correctas]") == [5, [2, 1, 0, 1, 2]])
    foto(c, "editor.png")
    k = c.evaluate("[PF.botonesQuePide(PARADIGMAS_BASE.find(p => p.id === 'cl_leng_rimas')), PARADIGMAS_BASE.filter(p => PF.botonesQuePide(p).length).length]")
    revisar("La decisión de rima trae sus respuestas", k == [[1, 2], 1], k)
    revisar("Sin errores de página", not errores, errores)
    ctx.browser.close()
srv.shutdown(); print(f"\n{len(fallos)} fallas"); sys.exit(bool(fallos))
