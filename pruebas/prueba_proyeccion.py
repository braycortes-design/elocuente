"""Mide lo que el paciente ve al proyectar: fuente lista, cruz centrada, texto dentro de la pantalla,
imágenes sin parpadeo, volteo y ajustes que no desarman la corrida.

Uso: python pruebas/prueba_proyeccion.py [carpeta_app]
"""
import functools, http.server, json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from navegador import abrir

APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "app"


class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(APP)))
threading.Thread(target=srv.serve_forever, daemon=True).start()

fallos, errores = [], []


def revisar(nombre, bien, dato=""):
    print(("OK    " if bien else "FALLA ") + nombre + (f"  [{dato}]" if dato != "" else ""))
    if not bien: fallos.append(nombre)


IMAGENES = """() => ['#a33','#3a3','#33a','#aa3'].map((c, i) => {
  const l = document.createElement('canvas'); l.width = 2400; l.height = 1600; const g = l.getContext('2d');
  for (let k = 0; k < 4000; k++) { g.fillStyle = `hsl(${(k * 37 + i * 90) % 360} 60% 50%)`; g.fillRect(Math.random() * 2400, Math.random() * 1600, 60, 60); }
  return l.toDataURL('image/png'); })"""

with sync_playwright() as p:
    nav = abrir(p)
    ctx = nav.new_context(viewport={"width": 1440, "height": 900})
    ctx.on("page", lambda pg: pg.on("pageerror", lambda e: errores.append(str(e))))
    con = ctx.new_page(); con.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
    con.wait_for_function("document.querySelectorAll('#lista button').length > 0")
    con.evaluate("document.querySelector('#splash')?.remove()")
    con.keyboard.press("Escape")
    imgs = con.evaluate(IMAGENES)

    def usar(sec, **aj):
        par = {"id": "propio_p", "nombre": "P", "descripcion": "", "instrucciones": "Mira la pantalla.", "secuencia": sec}
        base = dict(sujeto="p", run=1, tr=1, inicio="manual", simular=False, escala=1, espejo_h=False, espejo_v=False, area=100, dx=0, dy=0)
        con.evaluate("([p, a]) => { propios = [p]; ponerAjustes(a); seleccionarParadigma(p.id); }", [par, {**base, **aj}])

    usar([{"condicion": "reposo", "duracion": 30, "estimulo": {"clase": "fijacion"}}])
    with ctx.expect_page() as pp: con.evaluate("document.getElementById('bAbrir').click()")
    pac = pp.value; pac.set_viewport_size({"width": 1280, "height": 720}); pac.wait_for_load_state()
    pac.wait_for_function("estado === 'listo'"); pac.wait_for_timeout(700)

    f = pac.evaluate("[...document.fonts].map(x => x.weight + ':' + x.status)")
    revisar("La fuente de los estímulos está cargada antes de empezar", all(x.endswith(":loaded") for x in f), f)

    centro = """s => { const b = document.querySelector(s).getBoundingClientRect();
      return [Math.round(b.left + b.width / 2 - innerWidth / 2), Math.round(b.top + b.height / 2 - innerHeight / 2)]; }"""
    y = {}
    for n, c in {"cruz": {"grande": "+", "sub": "", "tipo": "fijacion"}, "cruz con texto": {"grande": "+", "sub": "descansa", "tipo": "fijacion"},
                 "palabra": {"grande": "casa", "sub": "", "tipo": "texto"}, "palabra con texto": {"grande": "casa", "sub": "di un verbo", "tipo": "texto"}}.items():
        pac.evaluate("c => mostrar(c)", c); y[n] = pac.evaluate(centro, "#grande")
    dy = [v[1] for v in y.values()]
    revisar("La cruz y las palabras quedan en el mismo centro", max(map(abs, dy)) <= 4, y)

    larga = "El perro que persiguió al gato por todo el parque terminó durmiendo bajo la sombra del árbol más grande"
    for v in ({"width": 1280, "height": 720}, {"width": 1024, "height": 768}):
        pac.set_viewport_size(v); pac.evaluate("t => mostrar({grande: t, sub: 'verdadero o falso', tipo: 'texto'})", larga); pac.wait_for_timeout(80)
        r = pac.evaluate("""() => { const c = s => { const r = document.createRange(); r.selectNodeContents(document.querySelector(s)); return r.getBoundingClientRect(); };
          const g = c('#grande'), s = c('#sub'); return { izq: Math.round(g.left), der: Math.round(innerWidth - g.right), arr: Math.round(g.top), sub: Math.round(innerHeight - s.bottom), choque: g.bottom > s.top + 1 }; }""")
        revisar(f"Una oración larga deja margen en {v['width']}×{v['height']}", min(r["izq"], r["der"]) >= v["width"] * .04 and r["arr"] > 0 and r["sub"] > 0 and not r["choque"], r)
    pac.set_viewport_size({"width": 1280, "height": 720})

    # Imágenes: en cada cuadro tras el cambio, lo visible debe ser la imagen que toca.
    usar([{"condicion": "ver", "duracion": 4, "estimulo": {"clase": "secuencia", "cada": .5, "items": [{"imagen": s, "nombre": f"i{i}"} for i, s in enumerate(imgs)]}}])
    pac.wait_for_function("estado === 'listo'"); pac.wait_for_timeout(1500)
    pac.evaluate("""() => { window.vacios = 0; window.vistos = 0; const o = mostrar; const ver = () => { if (estado === 'corriendo' && idxMostrado >= 0) { vistos++;
        const im = [...document.querySelectorAll('#escena img')].find(x => getComputedStyle(x).display !== 'none' && getComputedStyle(x).visibility !== 'hidden');
        if (!im || !im.complete || !im.naturalWidth) vacios++; } requestAnimationFrame(ver); }; requestAnimationFrame(ver); }""")
    con.evaluate("document.getElementById('bManual').click()")
    pac.wait_for_function("estado === 'terminado'", timeout=15000)
    v = pac.evaluate("[vacios, vistos, estadisticaCuadros().max_ms]")
    revisar("Las imágenes cambian sin cuadros vacíos", v[0] == 0, f"{v[0]} vacíos de {v[1]}; cuadro más largo {v[2]} ms")

    # Un ajuste de pantalla no debe desarmar ni reiniciar.
    usar([{"condicion": "reposo", "duracion": 1.2, "estimulo": {"clase": "fijacion"}}], inicio="trigger", tecla_trigger="s")
    pac.wait_for_function("estado === 'listo'")
    con.evaluate("document.getElementById('bArmar').click()"); pac.wait_for_function("estado === 'armado'")
    con.evaluate("const c = $('aEspejoH'); c.checked = true; c.dispatchEvent(new Event('change', {bubbles: true}))"); pac.wait_for_timeout(300)
    e = pac.evaluate("[estado, getComputedStyle(document.getElementById('escena')).transform]")
    revisar("Voltear con la tarea preparada no la desarma", e[0] == "armado", e[0])
    revisar("El volteo horizontal llega a la pantalla", e[1].startswith("matrix(-1"), e[1])

    # Espacio inicia aunque se espere el trigger, y también para repetir.
    if e[0] != "armado": con.evaluate("document.getElementById('bArmar').click()"); pac.wait_for_function("estado === 'armado'")
    con.bring_to_front(); con.keyboard.press("Space"); pac.wait_for_timeout(300)
    revisar("Espacio inicia aunque esté esperando el trigger", pac.evaluate("estado") == "corriendo", pac.evaluate("estado"))
    if pac.evaluate("estado") != "corriendo": pac.keyboard.press("s")
    pac.wait_for_function("estado === 'terminado'"); con.wait_for_function("ultimoEstado.estado === 'terminado'"); pac.wait_for_timeout(2500)
    con.keyboard.press("Space"); pac.wait_for_timeout(300)
    revisar("Espacio inicia otra corrida después de terminar", pac.evaluate("estado") == "corriendo", pac.evaluate("estado"))
    if pac.evaluate("estado") != "corriendo": con.evaluate("document.getElementById('bManual').click()")
    pac.wait_for_function("estado === 'terminado'")
    c = pac.evaluate("estadisticaCuadros()")
    revisar("La pausa entre corridas no cuenta como cuadro perdido", c["max_ms"] < 500, c["max_ms"])

    revisar("Sin errores de página", not errores, errores)
    nav.close()
srv.shutdown()
print(f"\n{len(fallos)} fallas"); sys.exit(bool(fallos))
