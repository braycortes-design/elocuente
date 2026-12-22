"""Cedrus Lumina sin el aparato: teclas como las manda en modo teclado y un puerto USB simulado con el protocolo XID.

Uso: python pruebas/prueba_lumina.py [carpeta_app]
No sustituye la prueba con el equipo: comprueba que Elocuente entiende lo que documenta Cedrus.
"""
import functools, http.server, sys, threading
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


# Puerto falso: reloj propio con 7 s de diferencia y deriva de 60 ppm; entrega con retraso de 1 a 16 ms, como FTDI.
PUERTO = """() => {
  const t0 = performance.now(), reloj = () => Math.floor((performance.now() - t0) * 1.00006 + 7000);
  const u32 = (n) => [n & 255, (n >> 8) & 255, (n >> 16) & 255, (n >>> 24) & 255];
  let ctl, libre = 0, baud = 0;
  const cola = []; // un USB nunca entrega los paquetes en desorden
  const sacar = (bytes) => { cola.push(bytes); const en = Math.max(performance.now() + 1 + Math.random() * 15, libre); libre = en;
    setTimeout(() => { try { const b = cola.shift(); // a veces parte el paquete en dos
      const k = Math.random() < .4 ? 1 + Math.floor(Math.random() * (b.length - 1)) : b.length;
      ctl.enqueue(Uint8Array.from(b.slice(0, k))); if (k < b.length) ctl.enqueue(Uint8Array.from(b.slice(k))); } catch (e) {} }, en - performance.now()); };
  const txt = (s) => [...s].map((c) => c.charCodeAt(0));
  const R = { _c1: () => txt('_xid1'), _d2: () => txt('0'), _d4: () => txt('2'), _d5: () => [48 + 29], _fo: () => txt('_fo1'), _e5: () => [...txt('_e5'), ...u32(reloj())] };
  window.falso = { reales: [], c10: 0,
    evento(puerto, tecla, pulsado, real = performance.now()) { falso.reales.push(performance.timeOrigin + real); sacar([107, puerto | (pulsado ? 16 : 0) | (tecla << 5), ...u32(reloj())]); },
    puerto: { async open(o) { baud = o.baudRate; this.readable = new ReadableStream({ start(c) { ctl = c; } });
        this.writable = new WritableStream({ write(b) { if (baud !== 115200) return; const s = String.fromCharCode(...b); if (s === 'c10') falso.c10++; if (R[s]) sacar(R[s]()); } }); },
      async close() {}, getInfo: () => ({ usbVendorId: 0x0403 }) } };
}"""

with sync_playwright() as p:
    nav = abrir(p)
    ctx = nav.new_context(viewport={"width": 1440, "height": 900})
    ctx.on("page", lambda pg: pg.on("pageerror", lambda e: errores.append(str(e))))
    con = ctx.new_page(); con.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
    con.wait_for_function("document.querySelectorAll('#lista button').length > 0")
    con.evaluate("document.querySelector('#splash')?.remove()"); con.keyboard.press("Escape")

    CL = "(l) => l.map(([key, code, shiftKey, eq, mas]) => { const c = PF.clasificar({key, code, shiftKey}, {equipo: eq, tecla_trigger: 's', teclas_respuesta: '1234', ...mas}); return c && (c.tipo === 'trigger' ? 'T' : c.tecla); })"
    casos = [(["^", "Digit6", True, "lumina", {}], "T"), (["&", "Digit6", True, "lumina", {}], "T"), (["Dead", "Digit6", True, "lumina", {}], "T"),
             (["1", "Digit1", False, "lumina", {}], "I1"), (["5", "Digit5", False, "lumina", {}], "I5"), (["6", "Digit6", False, "lumina", {}], "D1"), (["0", "Digit0", False, "lumina", {}], "D5"),
             (["1", "Digit1", False, "lumina", {"cambiar_manos": True}], "D1"), (["s", "KeyS", False, "lumina", {}], None),
             (["T", "KeyT", True, "lumina_ascii", {}], "T"), (["a", "KeyA", False, "lumina_ascii", {}], "I1"), (["A", "KeyA", True, "lumina_ascii", {}], "D1"),
             (["s", "KeyS", False, "teclado", {}], "T"), (["S", "KeyS", False, "teclado", {}], "T"), (["Shift", "ShiftLeft", True, "teclado", {}], None),
             (["A", "KeyA", True, "teclado", {"teclas_respuesta": "aA"}], "A"), (["a", "KeyA", False, "teclado", {"teclas_respuesta": "aA"}], "a")]
    r = con.evaluate(CL, [c for c, _ in casos]); esp = [e for _, e in casos]
    revisar("Cada tecla se lee como trigger o como su mano y botón, con teclado en inglés o español", r == esp, r)

    par = {"id": "propio_l", "nombre": "L", "descripcion": "", "instrucciones": "x", "secuencia": [{"condicion": "reposo", "duracion": 4.2, "estimulo": {"clase": "fijacion"}}]}
    con.evaluate("p => { propios = [p]; ponerAjustes({equipo:'lumina', tr:1, inicio:'trigger', simular:false}); seleccionarParadigma(p.id); }", par)
    with ctx.expect_page() as pp: con.evaluate("document.getElementById('bAbrir').click()")
    pac = pp.value; pac.wait_for_load_state(); pac.wait_for_function("estado === 'listo'")
    con.evaluate("document.getElementById('bArmar').click()"); pac.wait_for_function("estado === 'armado'"); con.bring_to_front()
    con.keyboard.press("Shift+Digit6"); pac.wait_for_function("estado === 'corriendo'")
    for k in ("Digit1", "Digit6", "Digit7"): con.keyboard.press(k)
    pac.bring_to_front(); pac.keyboard.press("Digit2")
    pac.wait_for_function("estado === 'terminado'", timeout=9000)
    r = pac.evaluate("resultados().respuestas.map(x => x.mano[0] + x.boton)")
    revisar("Modo teclado: arranca con el trigger y separa las manos desde ambas ventanas", r == ["i1", "d1", "d2", "i2"], r)

    # USB
    con.evaluate(PUERTO); con.evaluate("() => { const s = $('aEquipo'); s.value = 'lumina_usb'; s.dispatchEvent(new Event('change')); return Lumina.usar(falso.puerto); }")
    i = con.evaluate("[Lumina.info(), falso.c10]")
    revisar("USB: reconoce la Lumina, la pasa a XID y lee firmware y aislamiento", i[0]["conectada"] and i[0]["firmware"] == "2.2.9" and "2.3.0" in i[0]["texto"] and i[0]["aislada"] is True and i[1] == 1, i[0].get("texto"))
    pac.wait_for_function("estado === 'listo'")
    con.evaluate("document.getElementById('bArmar').click()"); pac.wait_for_function("estado === 'armado'")
    con.evaluate("""() => { falso.reales = []; let n = 0; const un = () => { falso.evento(2, 4, n % 2 === 0); setTimeout(() => falso.evento(2, 4, n % 2 !== 0), 6);
        if (n === 1) setTimeout(() => { falso.evento(0, 2, true); falso.evento(0, 2, false); falso.evento(1, 3, true); }, 300); if (++n < 5) setTimeout(un, 1000); }; un(); }""")
    pac.wait_for_function("estado === 'terminado'", timeout=9000)
    d = pac.evaluate("resultados()"); reales = con.evaluate("falso.reales")
    revisar("USB: un pulso por dinámica aunque lleguen dos flancos y cambie la polaridad", len(d["triggers"]) == 5 and d["pulsos_perdidos"] == 0, [x["t"] for x in d["triggers"]])
    revisar("USB: los botones llegan con su mano", [x["mano"][0] + str(x["boton"]) for x in d["respuestas"]] == ["i2", "d3"], d["respuestas"])
    from datetime import datetime
    err = datetime.fromisoformat(d["inicio_epoca"].replace("Z", "+00:00")).timestamp() * 1000 - reales[0]
    revisar("USB: el tiempo cero queda a menos de 4 ms del pulso real, con entrega de 1 a 16 ms", abs(err) < 4, f"{err:.1f} ms")

    # Panel de prueba: detecta un pulso perdido.
    con.evaluate("document.getElementById('bPrueba').click()")
    con.evaluate("() => { [0, 1, 2, 4, 5].forEach(t => anotarPrueba({tipo:'trigger'}, 1e12 + t * 1000)); anotarPrueba({tipo:'respuesta', mano:'derecha', boton:1, tecla:'D1'}, 1e12); }")
    v = con.evaluate("[$('pVeredicto').className, $('pN').textContent, document.querySelectorAll('.manos .visto').length]")
    revisar("La prueba de botones marca el pulso perdido y el botón", v == ["mal", "5 (1 perdidos)", 1], v)
    con.screenshot(path=str(Path(sys.argv[2]) / "prueba_botones.png") if len(sys.argv) > 2 else "/dev/null", type="png")
    revisar("Sin errores de página", not errores, errores)
    nav.close()
srv.shutdown(); print(f"\n{len(fallos)} fallas"); sys.exit(bool(fallos))
