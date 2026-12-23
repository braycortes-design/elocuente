"""Prueba del editor visual: crear paradigma, lista de textos, imagen, audio, reordenar,
persistencia al recargar, y corrida completa con imagen y audio.
Uso: python prueba_editor.py <carpeta_app> <carpeta_salida>
"""
import sys, json, time, math, wave, struct
from pathlib import Path
from playwright.sync_api import sync_playwright
from navegador import abrir

APP, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
OUT.mkdir(parents=True, exist_ok=True)

# Archivos de prueba: una imagen y un tono de 1 s.
from PIL import Image, ImageDraw
im = Image.new("RGB", (800, 600), (30, 90, 160)); d = ImageDraw.Draw(im)
d.ellipse((250, 150, 550, 450), fill=(240, 200, 60)); im.save(OUT / "sol.png")
with wave.open(str(OUT / "tono.wav"), "w") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
    w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 22050))) for i in range(22050)))

def ok(cond, msg):
    print(("OK   " if cond else "FALLA") + " " + msg)
    if not cond: raise SystemExit(1)

with sync_playwright() as p:
    b = abrir(p, args=["--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 1500, "height": 1000}, accept_downloads=True)
    con = ctx.new_page()
    errores = []
    con.on("pageerror", lambda e: errores.append(str(e)))
    con.goto((APP / "index.html").as_uri())
    con.evaluate("localStorage.setItem('pf_ajustes', JSON.stringify({sujeto:'ed', run:1, tr:0.5, inicio:'trigger', tecla_trigger:'s', teclas_respuesta:'1234', escala:1, simular:true}))")
    con.reload()
    con.click("#irEditor"); con.click("#bNuevo")
    # El editor ya trae tarjetas del paradigma anterior: hay que esperar a que se guarde y se seleccione el nuevo.
    con.wait_for_selector('#lista button.par.sel:text-is("Nuevo paradigma")')
    con.wait_for_selector("#editor .tarjeta")
    ok(con.locator("#lista button.par.sel").inner_text() == "Nuevo paradigma", "se creó y quedó seleccionado")

    # Nombre e instrucciones
    con.fill('#editor [data-k="nombre"]', "Prueba editor")
    con.fill('#editor [data-k="instrucciones"]', "Mira la pantalla.")
    # Grupo: 2 repeticiones; bloques cortos
    con.fill("#editor .grupo .rep", "2"); con.locator("#editor .grupo .rep").dispatch_event("change")
    durs = con.locator("#editor .tarjeta .dur input")
    for i in range(durs.count()):
        durs.nth(i).fill("2"); durs.nth(i).dispatch_event("change")
    # Bloque de tarea del grupo → lista que cambia, con 4 palabras cada 0.5 s
    tarea = con.locator('#editor .grupo .tarjeta').first
    tarea.locator("select.clase").select_option("secuencia")
    tarea = con.locator('#editor .grupo .tarjeta').first
    tarea.locator(".cada").fill("0.5"); tarea.locator(".cada").dispatch_event("change")
    tarea = con.locator('#editor .grupo .tarjeta').first
    tarea.locator("textarea.nuevo").fill("casa\nperro\nmesa\nsol")
    tarea.locator('[data-a="txt"]').click()
    ok(con.locator('#editor .grupo .tarjeta').first.locator(".item").count() == 4, "lista con 4 palabras")

    # Bloque de imagen al final
    con.click("#editor > .fila button[data-a=bloque]"); con.wait_for_timeout(100)
    ult = con.locator("#editor .ed-sec > .tarjeta").last
    ult.locator(".dur input").fill("2"); ult.locator(".dur input").dispatch_event("change")
    ult = con.locator("#editor .ed-sec > .tarjeta").last
    ult.locator(".cond").fill("imagen"); ult.locator(".cond").dispatch_event("change")
    ult = con.locator("#editor .ed-sec > .tarjeta").last
    ult.locator("select.clase").select_option("imagen")
    ult = con.locator("#editor .ed-sec > .tarjeta").last
    with con.expect_file_chooser() as fc:
        ult.locator("text=Elegir imagen").click()
    fc.value.set_files(str(OUT / "sol.png"))
    con.wait_for_selector("#editor .ed-sec > .tarjeta:last-child .item.img img")
    ok(True, "imagen cargada en el bloque")

    # Bloque de audio
    con.click("#editor > .fila button[data-a=bloque]"); con.wait_for_timeout(100)
    ult = con.locator("#editor .ed-sec > .tarjeta").last
    ult.locator(".dur input").fill("2"); ult.locator(".dur input").dispatch_event("change")
    ult = con.locator("#editor .ed-sec > .tarjeta").last
    ult.locator(".cond").fill("escucha"); ult.locator(".cond").dispatch_event("change")
    ult = con.locator("#editor .ed-sec > .tarjeta").last
    ult.locator("select.clase").select_option("audio")
    ult = con.locator("#editor .ed-sec > .tarjeta").last
    with con.expect_file_chooser() as fc:
        ult.locator("text=Elegir audio").click()
    fc.value.set_files(str(OUT / "tono.wav"))
    con.wait_for_selector("#editor .ed-sec > .tarjeta:last-child .item.aud")
    con.wait_for_timeout(500)
    ok("1.0 s" in con.locator("#editor .ed-sec > .tarjeta:last-child .item.aud").inner_text(), "duración del audio leída (1.0 s)")

    # Reordenar: subir el bloque de audio una posición (queda antes de la imagen)
    con.locator("#editor .ed-sec > .tarjeta").last.locator('button[title="Subir"]').click()
    conds = [c.input_value() for c in con.locator("#editor .ed-sec > .tarjeta .cond").all()]
    ok(conds[-2:] == ["escucha", "imagen"], f"reordenado con ↑ ({conds})")

    ok(con.inner_text("#erroresEd").strip() == "", "sin errores de validación")
    n_seg = con.locator("#linea .seg").count()
    ok(n_seg == 1 + 2 * 2 + 2, f"línea de tiempo con {n_seg} bloques")
    ok(con.inner_text("#cDur") == "0:14", f"duración total {con.inner_text('#cDur')}")
    # Clic en el segmento de la imagen → vista previa con imagen
    con.locator("#linea .seg").last.click()
    ok(con.locator("#vista img").count() == 1, "vista previa muestra la imagen")
    con.wait_for_timeout(600)
    con.screenshot(path=str(OUT / "1_editor.png"), full_page=True)

    # Persistencia
    con.reload(); con.click("#irEditor"); con.wait_for_selector("#editor .tarjeta")
    ok(con.locator("#lista button.par.sel").inner_text() == "Prueba editor", "sigue ahí después de recargar")
    ok(con.locator("#editor .item.img img").count() == 1 and con.locator("#editor .item.aud").count() == 1, "imagen y audio guardados")

    # Corrida
    with ctx.expect_page() as pp:
        con.click("#bUsar"); con.click("#bAbrir")
    pac = pp.value; pac.set_viewport_size({"width": 1280, "height": 720}); pac.wait_for_load_state()
    pac.on("pageerror", lambda e: errores.append("paciente: " + str(e)))
    con.wait_for_function("document.querySelector('#conexion').classList.contains('ok')", timeout=5000)
    con.click("#bArmar")
    con.wait_for_function("document.querySelector('#estadoTxt').textContent === 'Corriendo'", timeout=5000)
    time.sleep(2.7); pac.screenshot(path=str(OUT / "2_paciente_lista.png"))
    time.sleep(10.2); pac.screenshot(path=str(OUT / "3_paciente_imagen.png"))
    con.wait_for_function("document.querySelector('#estadoTxt').textContent === 'Terminó'", timeout=15000)
    r = json.loads(con.evaluate("localStorage.getItem('pf_ultima_corrida')"))
    print("eventos:", [(e["condicion"], e["onset"], e["estimulo"], e.get("audio_inicio")) for e in r["eventos"]])
    print("elementos:", [(i["onset"], i["estimulo"]) for i in r["items"]])
    ok(len(r["items"]) == 8, "8 palabras mostradas (4 × 2 repeticiones)")
    esc = [e for e in r["eventos"] if e["condicion"] == "escucha"][0]
    ok(esc.get("audio_inicio") is not None and abs(esc["audio_inicio"] - esc["onset"]) < 0.3, f"audio sonó al inicio del bloque (retraso {1000*(esc['audio_inicio']-esc['onset']):.0f} ms)")
    ok("[archivo incrustado]" in json.dumps(r["paradigma"]["plantilla"]), "la bitácora no lleva los archivos incrustados")
    links = con.eval_on_selector_all("#descargas a", "els => els.map(e => e.download)")
    print("archivos:", links)
    con.screenshot(path=str(OUT / "4_consola_fin.png"), full_page=True)
    ok(not errores, f"sin errores de JavaScript {errores}")
    b.close()
