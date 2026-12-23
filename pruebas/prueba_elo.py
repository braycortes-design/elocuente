#!/usr/bin/env python3
"""Elo, el ayudante: lleva a donde dice, no estorba en la corrida y no manda datos de más."""
import functools, http.server, json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from navegador import abrir

RAIZ = Path(__file__).resolve().parents[1]
fallos, errores, pedidos = [], [], []
def revisar(nombre, bien, detalle=""):
    print(("OK    " if bien else "FALLA ") + nombre + ("" if bien else f"  → {detalle}")); bien or fallos.append(nombre)

class Servidor(http.server.SimpleHTTPRequestHandler):
    respuesta = None
    def log_message(self, *a): pass
    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); pedidos.append(q)
        r = {"ok": True} if q.get("calentar") else Servidor.respuesta
        b = json.dumps(r or {"error": "no"}).encode(); self.send_response(200 if r else 503); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Servidor, directory=str(RAIZ)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}/app/"
GUIA = json.loads((t := (RAIZ / "app/guia_elo.js").read_text())[t.index("window.GuiaElo = ") + 17:].strip().rstrip(";"))
PAGINA = {"sesion": "index.html", "planear": "copiloto.html", "resultados": "analisis.html"}
SOLO_ESCRITORIO = {"rm_previa", "demo3d"}
CORTA = {"nombre": "Prueba corta", "instrucciones": "Mira la cruz", "secuencia": [{"condicion": "tarea", "duracion": 1.6, "estimulo": {"clase": "texto", "texto": "YA"}}]}

with sync_playwright() as p:
    nav = abrir(p)
    def contexto(visto=True, **k):
        ctx = nav.new_context(viewport={"width": 1440, "height": 860}, **k)
        ctx.add_init_script("try { sessionStorage.setItem('pf_splash', '1');" + ("localStorage.setItem('elo_visto', 'true');" if visto else "") + "} catch (e) { /* página en blanco */ }")
        ctx.on("page", lambda pg: pg.on("pageerror", lambda e: errores.append(str(e))))
        return ctx
    def abre(ctx, pagina):
        c = ctx.new_page(); c.goto(URL + pagina); c.wait_for_function("window.Elo && document.querySelector('.elo-figura .alambre').getAttribute('d')"); c.evaluate("document.querySelector('#splash')?.remove()"); return c
    nota = lambda c: c.evaluate("(() => { const g = document.querySelector('.elo-globo'); return !g.hidden && g.classList.contains('nota') && g.style.visibility === '' ? g.innerText : '' })()")
    espera_nota = lambda c: c.wait_for_function("(() => { const g = document.querySelector('.elo-globo'); return !!g && !g.hidden && g.classList.contains('nota') && g.style.visibility === '' })()", timeout=9000)

    # ---- llega a todos los lugares que promete (con movimiento reducido no hay que esperar los saltos) ----
    ctx = contexto(reduced_motion="reduce")
    for seccion, pagina in PAGINA.items():
        c = abre(ctx, pagina)
        revisar(f"{seccion}: vive en la barra y no la agranda", c.evaluate("(() => { const p = document.querySelector('.pie').getBoundingClientRect(), e = document.querySelector('#elo').getBoundingClientRect(); return p.height < 100 && e.top >= p.top && e.bottom <= p.bottom })()"), c.evaluate("document.querySelector('.pie').getBoundingClientRect().height"))
        mal = []
        for k, a in GUIA["acciones"].items():
            if a["seccion"] != seccion or k in SOLO_ESCRITORIO: continue
            c.evaluate("k => { Elo.volver(); Elo.llevar(k); }", k)
            try: espera_nota(c)
            except Exception: mal.append(k); continue
            m = c.evaluate("""() => { const r = document.querySelector('.elo-marca').getBoundingClientRect(), f = document.querySelector('.elo-figura').getBoundingClientRect(), g = document.querySelector('.elo-globo').getBoundingClientRect();
                const b = Elo.senalado.getBoundingClientRect(), aire = [b.left - r.left, b.top - r.top, r.right - b.right, r.bottom - b.bottom], dentro = x => x.left >= -1 && x.top >= -1 && x.right <= innerWidth + 1 && x.bottom <= innerHeight + 1; return { marca: r.width > 12 && r.height > 12 && r.bottom > 0 && r.top < innerHeight, figura: dentro(f), globo: dentro(g), derecha: aire.every(x => Math.abs(x - 7) < .6) } }""")
            if not all(m.values()): mal.append((k, m))
        revisar(f"{seccion}: encuentra y señala todo lo de la guía", not mal, mal)
        c.close()

    # ---- sin la Spark contesta con el manual ----
    c = abre(ctx, "index.html"); c.click("#elo")
    revisar("Se abre con ideas y el cursor en la caja", c.locator(".elo-ideas button").count() >= 3 and c.evaluate("document.activeElement.closest('.elo-globo') !== null"))
    def pregunta(c, texto):
        c.fill(".elo-globo input", texto); c.keyboard.press("Enter"); c.wait_for_function("!document.querySelector('.elo-charla .espera') && document.querySelector('.elo-charla p:last-of-type')?.className !== 'yo'")
        return c.inner_text(".elo-charla .elo >> nth=-1")
    r = pregunta(c, "no llega el trigger"); revisar("Sin Spark: contesta del manual y lo dice", "Probar botones y trigger" in r and "Sin la Spark" in c.inner_text(".elo-globo"), r)
    r = pregunta(c, "kiwi"); revisar("Si no sabe, no inventa", "no lo encontré" in r and not c.locator(".elo-charla .prim").count(), r)
    for q, esperado in {"el paciente ve la imagen volteada": "orientacion", "como cambio el tr": "tr", "la lumina no aparece": "botonera", "no conecta la spark": "servidor", "quiero ver los tractos": "difusion", "que hago ahora": "siguiente", "como practico sin resonador": "practicar", "no sabe leer": "paciente"}.items():
        r = c.evaluate("q => Elo.delManual(q).accion", q); revisar(f"Manual: «{q}»", r == esperado, r)
    c.keyboard.press("Escape"); revisar("Escape lo cierra", c.is_hidden(".elo-globo"))
    c.keyboard.press("F1"); revisar("F1 lo abre", c.is_visible(".elo-globo")); c.keyboard.press("Escape")

    # ---- con la Spark ----
    c.fill("#aSujeto", "P-SECRETO"); c.dispatch_event("#aSujeto", "change"); pedidos.clear()
    Servidor.respuesta = {"respuesta": "<img src=x onerror=alert(1)> Escríbelo en Ajustes.", "accion": "tr", "lesion": None}
    c.click("#elo"); r = pregunta(c, "¿dónde pongo el TR?")
    q = [x for x in pedidos if "pregunta" in x][-1]
    revisar("Manda la pregunta y la pantalla, no el código del participante", q["donde"]["seccion"] == "Sesión" and q["donde"]["sigue"] and "P-SECRETO" not in json.dumps(pedidos), q)
    revisar("La respuesta se muestra como texto", "<img" in r and not c.locator(".elo-charla img").count(), r)
    c.click(".elo-charla .prim"); espera_nota(c); revisar("«Llévame ahí» abre Ajustes y señala el TR", c.is_visible("#aTr") and c.get_attribute("body", "data-modo") == "ajustes")
    c.mouse.click(700, 60); revisar("Un clic en otro lado lo regresa a la barra", c.is_hidden(".elo-marca") and c.is_hidden(".elo-globo"))
    c.close()

    # ---- la lesión en palabras ----
    c = abre(ctx, "copiloto.html"); marcadas = lambda: c.evaluate("[...document.querySelectorAll('#regiones input:checked')].map(x => x.value)")
    c.check("#regiones input[value=occipital]"); c.select_option("#hemisferio", "izq")
    Servidor.respuesta = {"respuesta": "x", "accion": "region", "lesion": {"lado": "der", "regiones": ["broca", "insula"]}}
    c.click("#elo"); r = pregunta(c, "opérculo frontal derecho e ínsula")
    revisar("Dice qué marcaría y no marca nada solo", "Broca e ínsula del lado derecho" in r and marcadas() == ["occipital"], (r, marcadas()))
    revisar("Avisa que ya había algo marcado", "Cambiar lo que está marcado" in c.inner_text(".elo-charla"))
    c.click(".elo-charla .prim"); espera_nota(c); revisar("Al aceptar marca lado y regiones", marcadas() == ["broca", "insula"] and c.input_value("#hemisferio") == "der", marcadas())
    revisar("El plan cambió y quedó guardado", c.evaluate("JSON.parse(localStorage.copiloto_caso).regiones").sort() is None and "Lenguaje" in c.inner_text("#panelRutina"))
    c.click(".elo-globo >> text=Deshacer"); revisar("Deshacer deja todo como estaba", marcadas() == ["occipital"] and c.input_value("#hemisferio") == "izq" and c.evaluate("JSON.parse(localStorage.copiloto_caso).regiones") == ["occipital"], marcadas())
    Servidor.respuesta["lesion"] = {"lado": "", "regiones": ["motor"]}; c.click("#elo"); r = pregunta(c, "debilidad en la mano derecha por un tumor")
    revisar("Si el lado no está claro, no lo supone", "El lado elígelo tú" in r and "derecho" not in r, r)
    c.click(".elo-charla .prim"); espera_nota(c); revisar("Y señala dónde elegirlo", "Falta el lado" in nota(c) and c.input_value("#hemisferio") == "izq", nota(c))
    c.close(); ctx.close(); Servidor.respuesta = None

    # ---- recorrido completo entre secciones, con saltos ----
    ctx = contexto(); c = abre(ctx, "copiloto.html"); c.evaluate("Elo.llevar('recorrido')"); pasos = []
    for i in range(len(GUIA["recorrido"])):
        g = ctx.pages[-1]; g.bring_to_front(); espera_nota(g); pasos.append((g.url.split("/")[-1], g.inner_text(".elo-globo small"))); ultimo = i == len(GUIA["recorrido"]) - 1
        if not ultimo and GUIA["acciones"][GUIA["recorrido"][i + 1]["accion"]]["seccion"] != GUIA["acciones"][GUIA["recorrido"][i]["accion"]]["seccion"]:
            with ctx.expect_page(): g.click(".elo-globo .prim")
        else: g.click(".elo-globo .prim")
    n = len(GUIA["recorrido"]); revisar("El recorrido pasa por las tres secciones hasta el final", [x[1] for x in pasos] == [f"{i + 1} de {n}" for i in range(n)] and {x[0] for x in pasos} == set(PAGINA.values()), pasos)
    ctx.close()

    # ---- en la corrida no existe ----
    ctx = contexto(); c = abre(ctx, "index.html")
    c.set_input_files("#archivo", {"name": "corta.json", "mimeType": "application/json", "buffer": json.dumps(CORTA).encode()}); c.wait_for_function("document.querySelector('#nombre').textContent.includes('Prueba corta')")
    with ctx.expect_page() as nueva: c.click("#bAbrir")
    nueva.value.wait_for_load_state(); c.wait_for_function("conectada && ultimoEstado?.estado === 'listo'"); c.bring_to_front()
    c.click("#elo"); c.fill(".elo-globo input", "s s"); c.keyboard.press("s"); c.keyboard.press("Space"); c.wait_for_timeout(200)
    revisar("Escribirle no cuenta como trigger ni inicia la tarea", c.evaluate("ultimoEstado.estado") == "listo" and c.input_value(".elo-globo input") == "s ss ", c.input_value(".elo-globo input"))
    c.evaluate("enviar({ t: 'armar' })"); c.wait_for_function("document.body.dataset.fase === 'espera'"); c.wait_for_timeout(100)
    revisar("Al preparar se cierra y suelta el teclado", c.is_hidden(".elo-globo") and c.evaluate("document.activeElement === document.body"), c.evaluate("document.activeElement.outerHTML.slice(0, 90)"))
    c.evaluate("window.cambios = 0; new MutationObserver(m => window.cambios += m.length).observe(document.querySelector('.elo-figura'), { attributes: true, subtree: true })")
    c.click("#elo", force=True); c.keyboard.press("F1"); revisar("Con la tarea preparada su botón queda apagado y no se abre", c.is_disabled("#elo") and c.is_hidden(".elo-globo"))
    c.keyboard.press("s"); c.wait_for_function("document.body.dataset.fase === 'corriendo'", timeout=3000); revisar("El trigger entra igual", True)
    c.mouse.move(400, 300); c.mouse.move(900, 500); c.evaluate("Elo.llevar('tr')"); c.wait_for_timeout(700)
    revisar("No se mueve ni un punto durante la corrida", c.evaluate("window.cambios") == 0 and c.is_hidden(".elo-globo") and c.get_attribute("body", "data-fase") == "corriendo", c.evaluate("window.cambios"))
    c.wait_for_function("document.body.dataset.fase === 'fin'", timeout=8000); c.wait_for_timeout(400); revisar("Al terminar vuelve a moverse y a contestar", c.evaluate("window.cambios") > 0 and c.is_enabled("#elo"))
    revisar("No está en la pantalla del paciente", nueva.value.evaluate("!window.Elo && !document.querySelector('[class^=elo-]')"))
    c.emulate_media(media="print"); revisar("No sale en lo impreso", not c.is_visible("#elo") and not c.is_visible(".elo-figura")); c.emulate_media(media="screen")

    # ---- en Paradigmas no hay barra ----
    c.click("#irEditor"); c.wait_for_timeout(250); revisar("Sin barra no queda flotando", c.is_hidden("#elo") and c.is_hidden(".elo-figura"))
    c.keyboard.press("F1"); c.wait_for_timeout(250); g = c.locator(".elo-globo").bounding_box(); f = c.locator(".elo-figura").bounding_box()
    revisar("Con F1 se asoma abajo a la izquierda, con su globo encima", c.is_visible(".elo-figura") and f["y"] > 700 and g["y"] + g["height"] <= f["y"] + 20 and g["y"] >= 0, (g, f))
    c.keyboard.press("Escape"); c.wait_for_timeout(250); revisar("Y con Escape se va", c.is_hidden(".elo-figura"))
    c.evaluate("Elo.volver(); void Elo.llevar('exportar')") if "exportar" in GUIA["acciones"] else c.evaluate("Elo.volver(); void Elo.llevar('nuevo_paradigma')"); espera_nota(c); revisar("Ahí también señala", c.is_visible(".elo-figura"))
    c.evaluate("Elo.volver()"); c.wait_for_timeout(250); revisar("Y al terminar se guarda", c.is_hidden(".elo-figura")); c.evaluate("irModo('sesion')"); c.wait_for_timeout(250); revisar("De vuelta en la sesión está en su lugar", c.is_visible(".elo-figura"))

    # ---- se puede quitar ----
    c.click("#irAjustes"); c.uncheck("#aElo"); revisar("Se oculta desde Ajustes", c.is_hidden("#elo") and c.is_hidden(".elo-figura"))
    d = abre(ctx, "copiloto.html"); revisar("Y también en las otras secciones", d.is_hidden("#elo")); d.close()
    c.check("#aElo"); revisar("Se vuelve a mostrar", c.is_visible("#elo")); ctx.close()

    # ---- la primera vez saluda, una sola vez ----
    ctx = contexto(visto=False); c = abre(ctx, "index.html"); espera_nota(c); revisar("Saluda la primera vez", "soy Elo" in nota(c), nota(c))
    c.click("#lista button.par >> nth=2"); revisar("El saludo no estorba los clics", c.is_hidden(".elo-globo") and "sel" in (c.get_attribute("#lista button.par >> nth=2", "class") or ""))
    c.reload(); c.wait_for_timeout(3200); revisar("No vuelve a saludar", c.is_hidden(".elo-globo"))

revisar("Sin errores en la página", not errores, errores)
print(f"\n{len(fallos)} fallas"); sys.exit(bool(fallos))
