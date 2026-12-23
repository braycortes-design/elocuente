"""El TR medido con los triggers durante la corrida: cálculo, avisos, dinámicas y lo que se guarda.

Uso: python pruebas/prueba_tr_vivo.py [carpeta_app] [carpeta_capturas]
"""
import functools, http.server, json, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from navegador import abrir

APP = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "app"
CAP = Path(sys.argv[2]) if len(sys.argv) > 2 else None
if CAP: CAP.mkdir(parents=True, exist_ok=True)


class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(APP)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
fallos, errores = [], []


def revisar(nombre, bien, dato=""):
    print(("OK    " if bien else "FALLA ") + nombre + ("" if bien else f"  [{dato}]"))
    if not bien: fallos.append(nombre)


CALCULO = """() => {
  const P = (tr, n, o = {}) => Array.from({length: n}, (_, i) => i * tr + (o.ruido ? o.ruido[i % o.ruido.length] : 0)).filter((_, i) => !(o.sin || []).includes(i)).concat(o.mas || []).sort((a, b) => a - b);
  const T = (l, prog) => { const x = PF.trEnVivo(l, prog); return [x.tipo, x.valor, x.motivo ?? null]; };
  const ruido = [0, .006, -.004, .008, -.007, .003, -.002, .005];
  // Barrido con azar fijo: retraso de 0 a 8 ms por pulso, como el de un teclado USB.
  let s = 7; const azar = () => (s = (s * 16807) % 2147483647) / 2147483647;
  let falsos = 0, mal = 0, tarde = 0, peor = 0;
  for (let k = 0; k < 400; k++) {
    const tr = +(0.8 + azar() * 3.2).toFixed(3), l = Array.from({length: 80}, (_, i) => i * tr + azar() * .008);
    for (let n = 3; n <= 80; n++) if (PF.trEnVivo(l.slice(0, n), tr).tipo !== 'igual') falsos++;
    const otro = +(tr * 1.2).toFixed(3); // el programado no coincide
    if (PF.trEnVivo(l.slice(0, 3), otro).tipo !== 'cambio') tarde++;
    const f = PF.trEnVivo(l, otro); if (f.valor !== tr) mal++; peor = Math.max(peor, Math.abs(f.medido - tr));
  }
  return {
    pocos: T(P(3, 2), 3), igual: T(P(3, 3), 3), cambio: T(P(2.5, 3), 3), subio: T(P(5, 4), 3), ruido: T(P(2.5, 12, {ruido}), 3),
    hueco: T(P(2.5, 14, {sin: [6]}), 3), doble: T(P(2.5, 14, {mas: [5.05]}), 3), fino: T(P(2.107, 60, {ruido}), 2.1), epoca: T(P(2.5, 8).map((x) => x + 1.79e9), 3),
    mitad: T(P(1.5, 5), 3), dos: T(P(6, 4), 3), tres: T(P(9, 4), 3), corte: T(P(3 / 16, 40), 3), irregular: T([0, 1, 5, 6.5, 12, 12.4, 19], 3), sinTr: T(P(3, 5), 0),
    barrido: {falsos, mal, tarde, peor_ms: +(peor * 1000).toFixed(3)},
    avisos: [PF.avisoTr({tipo: 'cambio', valor: 2.5, programado: 3, usado: 2.5}, 240), PF.avisoTr({tipo: 'cambio', valor: 5, programado: 3, usado: 5}, 240), PF.avisoTr({tipo: 'cambio', valor: 2.5, programado: 3, usado: 3}, 240),
      PF.avisoTr({tipo: 'duda', motivo: 'multiplo', valor: 9, programado: 3, usado: 3}, 240), PF.avisoTr({tipo: 'igual', valor: 3, programado: 3, usado: 3}, 240)] };
}"""

with sync_playwright() as p:
    ctx = abrir(p).new_context(viewport={"width": 1440, "height": 1000})
    ctx.on("page", lambda pg: pg.on("pageerror", lambda e: errores.append(str(e))))
    c = ctx.new_page(); c.goto(f"http://127.0.0.1:{srv.server_port}/index.html")
    c.wait_for_function("document.querySelectorAll('#lista button').length > 0")
    c.evaluate("document.querySelector('#splash')?.remove()")

    r = c.evaluate(CALCULO)
    revisar("Con dos triggers no opina; con tres reconoce el TR programado", r["pocos"][0] is None and r["igual"][:2] == ["igual", 3], r)
    revisar("Con tres triggers reconoce otro TR, más corto o más largo", r["cambio"][:2] == ["cambio", 2.5] and r["subio"][:2] == ["cambio", 5], r)
    revisar("Aguanta ruido, un pulso perdido, uno doble y horas absolutas", all(r[k][:2] == ["cambio", 2.5] for k in ("ruido", "hueco", "doble", "epoca")), r)
    revisar("Distingue 2.107 de 2.1 al juntar pulsos", r["fino"][:2] == ["cambio", 2.107], r["fino"])
    revisar("La mitad, el doble, el triple y un pulso por corte quedan en duda", [r[k][0] for k in ("mitad", "dos", "tres", "corte")] == ["duda"] * 4 and [r[k][2] for k in ("mitad", "dos", "tres", "corte")] == ["mitad", "multiplo", "multiplo", "corte"], r)
    revisar("Pulsos irregulares o sin TR: no opina", r["irregular"][0] is None and r["sinTr"][0] is None, r)
    b = r["barrido"]; revisar("400 TR al azar con 8 ms de ruido: sin avisos falsos y valor exacto al milisegundo", b["falsos"] == 0 and b["mal"] == 0 and b["tarde"] == 0, b); print("     ", b)
    a = r["avisos"]
    revisar("El aviso dice dinámicas y dónde se corta la secuencia", "necesita 96 dinámicas" in a[0] and "siguen 80" in a[0] and "3:20" in a[0] and "4:00" in a[0] and "alcanza" in a[1] and "sigue contando con 3 s" in a[2] and "3 veces" in a[3] and a[4] == "", a)

    # ---- corridas de 7.2 s; el Philips manda los pulsos con su hora ----
    par = {"id": "propio_tr", "nombre": "TR", "descripcion": "", "instrucciones": "x", "secuencia": [
        {"repetir": 3, "bloques": [{"condicion": "tarea", "duracion": 1.2, "estimulo": {"clase": "letra", "texto": ["P"], "sub": ""}}, {"condicion": "reposo", "duracion": 1.2, "estimulo": {"clase": "fijacion"}}]}]}
    c.evaluate("p => { propios = [p]; ponerAjustes({equipo:'teclado', tr:1, inicio:'trigger', simular:false, sujeto:'P1'}); seleccionarParadigma(p.id); }", par)
    with ctx.expect_page() as pp: c.evaluate("$('bAbrir').click()")
    q = pp.value; q.wait_for_function("estado === 'listo'"); c.bring_to_front(); c.wait_for_function("conectada && ultimoEstado")
    PULSOS = "([tr, n]) => { clearInterval(window._p); const e0 = performance.timeOrigin + performance.now() + 50; for (let i = 0; i < n; i++) setTimeout(() => enviar({t:'entrada', entrada:{tipo:'trigger'}, epoca: e0 + i * tr * 1000}), 50 + i * tr * 1000); }"

    def correr(programado, real, n):
        c.evaluate("t => { $('aTr').value = t; $('aTr').dispatchEvent(new Event('change')); }", programado)
        q.wait_for_function("t => estado === 'listo' && Number(aj.tr) === t", arg=programado)
        if c.is_visible("#bRepetir") or c.evaluate("!!fin"): c.click("#bSiguiente")  # «Repetir la tarea»
        c.click("#bArmar"); q.wait_for_function("estado === 'armado'"); c.evaluate(PULSOS, [real, n])

    def terminar():
        c.wait_for_function("ultimoEstado.estado === 'terminado' && !$('descargas').hidden", timeout=15000)
        return json.loads(c.evaluate("localStorage.getItem('pf_ultima_corrida')")), json.loads(c.evaluate("localStorage.getItem('pf_corridas')"))[0], c.inner_text("#descargas")

    correr(1, 0.8, 9)
    c.wait_for_function("!$('avisoTr').hidden"); n = c.evaluate("ultimoEstado.triggers"); t = c.inner_text("#avisoTr")
    revisar("Avisa con el tercer trigger y ajusta TR y dinámicas", n <= 4 and "0.8 s" in t and "necesita 9 dinámicas" in t and "siguen 8" in t and c.input_value("#aTr") == "0.8" and c.inner_text("#vTrig").endswith("/ 9") and c.inner_text("#cDin") == "9", [n, t, c.inner_text("#vTrig"), c.inner_text("#cDin")])
    revisar("El intervalo deja de verse en rojo y no cuenta pulsos perdidos", c.locator("#vIntervalo .malo").count() == 0 and c.inner_text("#vPerdidos") == "", c.inner_text("#vPerdidos"))
    if CAP: c.screenshot(path=str(CAP / "tr_1_ajustado.png"))
    c.click("#avisoTr button"); c.wait_for_function("ultimoEstado.tr.usado === 1")
    t = c.inner_text("#avisoTr"); revisar("Se puede volver al TR programado y arrepentirse", "sigue contando con 1 s" in t and c.input_value("#aTr") == "1", t)
    c.click("#avisoTr button"); c.wait_for_function("ultimoEstado.tr.usado === 0.8")
    revisar("Los botones del aviso no se quedan con la barra espaciadora", c.evaluate("document.activeElement === document.body"))
    d, u, txt = terminar()
    revisar("Los bloques no se movieron", len(d["eventos"]) == 6 and max(abs(e["onset"] - e["programado"]) for e in d["eventos"]) < 0.06, [[e["onset"], e["programado"]] for e in d["eventos"]])
    v = d["tr_en_vivo"]; revisar("Guarda el TR usado, el programado y de dónde salió", d["ajustes"]["tr"] == 0.8 and (v["programado"], v["usado"], v["origen"]) == (1, 0.8, "medido con los triggers") and abs(v["medido"] - 0.8) < 0.001, v)
    revisar("El cierre compara contra las dinámicas nuevas", "9 triggers de 9" in txt and "TR de 0.8 s" in txt, txt)
    revisar("Sin aviso al terminar, y la siguiente tarea sale con el TR medido", c.is_hidden("#avisoTr") and c.input_value("#aTr") == "0.8" and u["tr"] == 0.8 and u["tr_medido"] is True, u)

    an = ctx.new_page(); pedido = []
    an.route("**/api/**", lambda ruta: (pedido.append(ruta.request.post_data), ruta.fulfill(status=500, body="{}"))[1]); an.goto(f"http://127.0.0.1:{srv.server_port}/analisis.html"); an.wait_for_selector("#corridas .serie")
    revisar("El análisis dice que el TR es medido", "0.8 s (medido)" in an.inner_text("#corridas"), an.inner_text("#corridas"))
    an.evaluate("() => { sessionStorage.setItem('x', 1); $('bAnalizar').disabled = false; $('bAnalizar').onclick(); }"); an.wait_for_timeout(400)
    cuerpo = next((json.loads(x) for x in pedido if x and "corridas" in x), None)
    revisar("Al servidor va sin TR y con la hora de los pulsos, para compararlo con el NIfTI", bool(cuerpo) and cuerpo["corridas"][0]["tr"] is None and len(cuerpo["corridas"][0]["sincronia"]["pulsos"]) == 9, cuerpo); an.close()

    # ---- la secuencia termina antes ----
    correr(0.8, 0.8, 5)
    c.wait_for_function("ultimoEstado.triggers >= 4"); revisar("Con el TR correcto no hay aviso", c.is_hidden("#avisoTr"))
    c.wait_for_function("!$('avisoTr').hidden", timeout=6000); t = c.inner_text("#avisoTr")
    revisar("Avisa si dejan de llegar triggers a media tarea", "último trigger llegó en 0:03" in t and "0:07" in t and c.evaluate("ultimoEstado.estado") == "corriendo", t)
    if CAP: c.screenshot(path=str(CAP / "tr_2_sin_pulsos.png"))
    d, u, txt = terminar(); revisar("Y al cerrar lo repite", "5 triggers de 9" in txt and d["tr_en_vivo"]["origen"] == "programado", txt)

    # ---- el doble: puede ser otro TR o pulsos perdidos ----
    correr(0.6, 1.2, 6)
    c.wait_for_function("!$('avisoTr').hidden"); t = c.inner_text("#avisoTr")
    revisar("Si llega el doble pregunta y no cambia nada solo", "Es el doble" in t and c.input_value("#aTr") == "0.6" and c.locator("#avisoTr button").all_inner_texts() == ["Usar 1.2 s", "Sigue en 0.6 s"], [t, c.locator("#avisoTr button").all_inner_texts()])
    if CAP: c.screenshot(path=str(CAP / "tr_3_duda.png"))
    c.click("#avisoTr button >> nth=0"); c.wait_for_function("ultimoEstado.tr.usado === 1.2")
    revisar("Al confirmarlo se ajusta", c.input_value("#aTr") == "1.2" and "alcanza" in c.inner_text("#avisoTr"), c.inner_text("#avisoTr"))
    d, u, txt = terminar(); revisar("Queda como medido", d["tr_en_vivo"]["origen"] == "medido con los triggers" and "6 triggers de 6" in txt, d["tr_en_vivo"])

    # ---- cambiar el TR a mano durante la corrida ----
    correr(1.2, 1.2, 6); c.wait_for_function("ultimoEstado.triggers >= 1")
    c.evaluate("() => { $('aTr').value = '1.1'; $('aTr').dispatchEvent(new Event('change')); }"); c.wait_for_function("ultimoEstado.tr?.usado === 1.1")
    c.wait_for_timeout(600); revisar("El TR escrito a mano se respeta y no reinicia la tarea", c.input_value("#aTr") == "1.1" and c.evaluate("ultimoEstado.estado") == "corriendo")
    d, u, txt = terminar(); revisar("Queda como elegido por el técnico", d["ajustes"]["tr"] == 1.1 and d["tr_en_vivo"]["origen"] == "elegido por el técnico" and u["tr_medido"] is False, [d["tr_en_vivo"], u["tr_medido"]])

    # ---- probador ----
    c.click("#irAjustes"); c.click("#bPrueba"); c.evaluate("() => { for (let i = 0; i < 6; i++) anotarPrueba({tipo:'trigger'}, 1.79e12 + i * 2500); }")
    revisar("El probador ofrece usar el TR que llega", c.inner_text("#pUsarTr") == "Usar 2.5 s" and c.inner_text("#pN") == "6" and "2.5 s" in c.inner_text("#pVeredicto"), c.inner_text("#pVeredicto"))
    if CAP: c.screenshot(path=str(CAP / "tr_4_probador.png"))
    c.click("#pUsarTr"); revisar("Y con un clic queda bien", c.input_value("#aTr") == "2.5" and c.get_attribute("#pVeredicto", "class") == "ok" and c.is_hidden("#pUsarTr"), c.inner_text("#pVeredicto"))
    c.click("#pCerrar"); c.wait_for_timeout(300)  # el cuadro avisa que cerró un momento después
    e = c.evaluate("Object.fromEntries(puntosRevision().map(({id, estado}) => [id, estado]))"); revisar("La revisión previa da por bueno el trigger", e["trigger"] == "ok", e)

revisar("Sin errores de JavaScript", not errores, errores)
print(f"\n{'TODO BIEN' if not fallos else 'FALLARON ' + str(len(fallos))}"); sys.exit(bool(fallos))
