"""Prueba del inicio manual con barra espaciadora (sin trigger ni simulación)."""
import sys, json, time
from pathlib import Path
from playwright.sync_api import sync_playwright
from navegador import abrir
APP = Path(sys.argv[1]).resolve()
CORTO = {"id": "propio_prueba", "nombre": "Prueba corta", "instrucciones": "Prueba",
  "secuencia": [{"condicion": "reposo", "duracion": 1, "estimulo": {"clase": "fijacion"}},
                {"repetir": 2, "bloques": [{"condicion": "tarea", "duracion": 1, "estimulo": {"clase": "texto", "texto": "MANO"}},
                                           {"condicion": "reposo", "duracion": 1, "estimulo": {"clase": "fijacion"}}]}]}
with sync_playwright() as p:
    b = abrir(p); ctx = b.new_context()
    con = ctx.new_page(); con.goto((APP / "index.html").as_uri())
    con.evaluate("""(p) => { localStorage.setItem('pf_paradigmas_propios', JSON.stringify([p]));
      localStorage.setItem('pf_ajustes', JSON.stringify({sujeto:'m', run:1, tr:2, inicio:'manual', tecla_trigger:'s', teclas_respuesta:'1234', escala:1, simular:false})); }""", CORTO)
    con.reload(); con.click("text=Prueba corta")
    with ctx.expect_page() as pp: con.click("#bAbrir")
    pac = pp.value; pac.wait_for_load_state()
    con.wait_for_function("document.querySelector('#conexion').classList.contains('ok')")
    con.click("#bArmar"); time.sleep(0.6)
    print("estado tras Preparar:", con.text_content("#estadoTxt"), "|", con.text_content("#estadoSub"))
    con.keyboard.press("s")   # en modo manual la tecla del trigger NO debe arrancar
    time.sleep(0.4); print("tras tecla s:", con.text_content("#estadoTxt"))
    con.keyboard.press(" ")
    con.wait_for_function("document.querySelector('#estadoTxt').textContent === 'Corriendo'", timeout=3000)
    print("tras espacio:", con.text_content("#estadoTxt"))
    con.wait_for_function("document.querySelector('#estadoTxt').textContent === 'Terminó'", timeout=10000)
    r = json.loads(con.evaluate("localStorage.getItem('pf_ultima_corrida')"))
    print("eventos:", [(e["condicion"], e["onset"]) for e in r["eventos"]])
    print("triggers:", r["triggers"])
    b.close()
