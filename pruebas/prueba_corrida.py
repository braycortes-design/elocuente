"""Prueba de punta a punta en Chromium sin pantalla: consola + pantalla del paciente,
resonador simulado, respuestas por teclado, y revisión de los archivos generados.
Uso: python prueba_corrida.py <carpeta_app> <carpeta_salida>
"""
import sys, json, time, threading, http.server, functools, socketserver
from pathlib import Path
from playwright.sync_api import sync_playwright
from navegador import abrir

APP, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
OUT.mkdir(parents=True, exist_ok=True)

Handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(APP))
Handler.log_message = lambda *a: None
srv = socketserver.TCPServer(("127.0.0.1", 0), Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL0 = (APP / "index.html").as_uri() if "--file" in sys.argv else f"http://127.0.0.1:{port}/index.html"
print("abriendo", URL0)

CORTO = {
    "id": "propio_prueba", "nombre": "Prueba corta", "descripcion": "reposo 2 s + 3 × (tarea 2 s, reposo 2 s)",
    "instrucciones": "Instrucciones de prueba.\nSegunda línea.",
    "secuencia": [
        {"condicion": "reposo", "duracion": 2, "estimulo": {"clase": "fijacion"}},
        {"repetir": 3, "bloques": [
            {"condicion": "palabras", "duracion": 2, "estimulo": {"clase": "letra", "texto": ["P", "M", "C"], "sub": "piensa palabras"}},
            {"condicion": "reposo", "duracion": 2, "estimulo": {"clase": "fijacion"}}]}]}

with sync_playwright() as p:
    b = abrir(p, args=["--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    con = ctx.new_page()
    con.goto(URL0)
    con.screenshot(path=str(OUT / "1_consola_inicio.png"), full_page=True)
    con.evaluate("""(p) => { localStorage.setItem('pf_paradigmas_propios', JSON.stringify([p]));
        localStorage.setItem('pf_ajustes', JSON.stringify({sujeto:'prueba', run:1, tr:0.5, inicio:'trigger', tecla_trigger:'s', teclas_respuesta:'1234', escala:1, simular:true})); }""", CORTO)
    con.reload()
    con.click("text=Prueba corta")
    with ctx.expect_page() as pp:
        con.click("#bAbrir")
    pac = pp.value
    pac.set_viewport_size({"width": 1280, "height": 720})
    pac.wait_for_load_state()
    con.wait_for_function("document.querySelector('#conexion').classList.contains('ok')", timeout=5000)
    pac.screenshot(path=str(OUT / "2_paciente_instrucciones.png"))
    con.click("#bArmar")
    con.wait_for_function("document.querySelector('#estadoTxt').textContent === 'Corriendo'", timeout=5000)
    t_ini = time.time()
    # respuestas en la consola (se reenvían) y en la ventana del paciente
    time.sleep(2.6); con.keyboard.press("1")
    pac.keyboard.press("2")
    time.sleep(0.4)
    pac.screenshot(path=str(OUT / "3_paciente_tarea.png"))
    con.screenshot(path=str(OUT / "4_consola_corriendo.png"), full_page=True)
    con.wait_for_function("document.querySelector('#estadoTxt').textContent === 'Terminó'", timeout=30000)
    print("duración real de pared:", round(time.time() - t_ini, 2), "s")
    con.screenshot(path=str(OUT / "5_consola_fin.png"), full_page=True)
    r = json.loads(con.evaluate("localStorage.getItem('pf_ultima_corrida')"))
    (OUT / "corrida.json").write_text(json.dumps(r, indent=2, ensure_ascii=False))
    con.click("#descargas summary")
    links = con.eval_on_selector_all("#descargas a", "els => els.map(e => e.download)")
    print("archivos:", links)
    for n in links:
        if n.endswith("events.tsv"):
            with con.expect_download() as d:
                con.click(f"text={n}")
            d.value.save_as(str(OUT / n)); print((OUT / n).read_text())
    b.close()
srv.shutdown()

print("eventos (onset real vs programado):")
for e in r["eventos"]:
    print(f"  {e['bloque']:>2} {e['condicion']:<9} {e['onset']:7.3f} vs {e['programado']:5.1f}  dif {1000*(e['onset']-e['programado']):6.1f} ms  dur {e['duracion']}")
print("triggers:", len(r["triggers"]), "intervalo medio", r["intervalo_trigger_medio"])
print("respuestas:", r["respuestas"])
print("cuadros:", r["cuadros"])
