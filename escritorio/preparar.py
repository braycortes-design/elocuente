"""Arma la suite de escritorio en una carpeta nueva, fuera del repositorio."""
from pathlib import Path
import re
import shutil
import sys

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
WEB = RAIZ / "app"


def cambiar(texto, patron, valor):
    resultado, n = re.subn(patron, lambda _: valor, texto)
    if n != 1:
        raise ValueError(f"Revisar la integración con la consola ({n} coincidencias de {patron!r})")
    return resultado


def consola(texto):
    # Se comparten con el navegador el editor, la sincronización y el registro.
    texto = cambiar(texto, r'(?s)<nav aria-label="Secciones">.*?</nav>', """<nav aria-label="Secciones">
    <button id="irProtocolo" data-vista="protocolo">Planear</button>
    <button id="irParadigmas" data-vista="paradigmas" aria-current="page">Sesión</button>
    <button id="irPostproceso" data-vista="postproceso">Resultados</button>
  </nav>""")
    texto = cambiar(texto, r'(?m)^.*<a href="analisis.html".*$',
                    '    `<p><button class="b" id="abrirPost">Ver las corridas en Resultados</button></p>` +')
    texto = cambiar(texto, r'<main>', '<main id="paradigmas">')
    texto = cambiar(texto, r'</main>', """</main>
<iframe hidden id="protocolo" title="Copiloto prequirúrgico"></iframe>
<iframe hidden id="postproceso" title="Postproceso"></iframe>""")
    texto = cambiar(texto, r'(?s)<details id="ayudaInstalacion">.*?</details>',
                    '<p class="nota" id="versionApp" role="status"></p>\n          <button class="b" id="bBuscarVersion" type="button" hidden>Buscar actualizaciones</button>')
    texto = cambiar(texto, r'<button type="button" id="irEditor"', '<button type="button" id="bActualizar" hidden>Actualizar</button>\n    <button type="button" id="irEditor"')
    texto = cambiar(texto, r'(?m)^.*rel="manifest".*$', "")
    texto = cambiar(texto, r'<script src="instalacion.js" defer></script>', "")
    texto = cambiar(texto, r'</head>', '<link rel="stylesheet" href="escritorio.css">\n</head>')
    texto = cambiar(texto, r'(?s)// ---------- splash .*?(?=// ---------- arranque)',
                    (AQUI / "arranque.js").read_text() + "\n")
    texto = cambiar(texto, r'</h1>', '</h1>\n  <span class="firma">by RadCortex</span>')
    texto = cambiar(texto, r'cambiarPestana\("editor"\); montarEditor\(\); pintarTodo\(\); pintarConexion\(\);',
                    'cambiarPestana(actual().base ? "tabla" : "editor"); montarEditor(); pintarTodo(); pintarConexion();')
    texto = cambiar(texto, r'(?s)<!-- monitores del navegador -->.*?<!-- fin de monitores -->',
        """<label id="seleccion" hidden>Proyector<select id="destino"></select></label>
      <div class="fila">
        <button class="b" id="bProyectar" disabled>Proyectar</button>
        <button class="b" id="bAbrir">Abrir en ventana</button>
      </div>""")
    texto = cambiar(texto, r'(?s)// ---------- proyección sin arrastrar ventanas.*?(?=window.addEventListener\("message")', "")
    texto = cambiar(texto, r'(?s)let cast = null;.*?(?=function cargarEnPantalla)',
                    'const castActiva = () => false;\nfunction enviar(m) { if (pac && !pac.closed) pac.postMessage(m, location.origin); }\n')
    texto = cambiar(texto, r'(?m)^.*src="paradigmas_clinicos.js".*$',
                    '<script src="paradigmas_clinicos.js"></script>\n<script src="ensayos.js"></script>')
    texto = texto.replace("en este navegador", "en este equipo").replace("Sin pantalla", "Sin proyección")
    return cambiar(texto, r'</body>', '<script src="proyeccion.js"></script>\n<script src="suite.js"></script>\n<script src="actualizar.js"></script>\n</body>')


def modulo(html, pagina):
    html = cambiar(html, r'</head>', '<link rel="stylesheet" href="modulos.css">\n<link rel="stylesheet" href="estudio3d.css"><link rel="stylesheet" href="revision_rm.css">\n</head>')
    # El encabezado es el de la ventana; aquí sólo queda el botón de tema, que la página usa por dentro.
    html = cambiar(html, r'(?s)<header>.*?</header>', '<button class="tema" id="bTema" hidden></button>')
    html = cambiar(html, r'</body>', '<script src="motor_3d.js"></script>\n<script src="estudio3d.js"></script><script src="revision_rm.js"></script>\n</body>')
    if pagina == "copiloto":
        html = cambiar(html, r'</head>', '<link rel="stylesheet" href="topografia.css">\n</head>')
        html = cambiar(html, r'<!-- rm previa -->', '<div id="topografia"></div><p id="sparkPersonal" role="status" hidden></p>')
        html = cambiar(html, r'</body>', '<script src="topografia.js"></script>\n</body>')
        html = cambiar(html, r'(?s)function ajustesConsola\(tr\).*?(?=async function crearEnsayo)',
                       (AQUI / "protocolos.js").read_text() + "\n")
        html = cambiar(html, r'<!-- protocolos -->', """<div class="planes"><select id="misProtocolos" aria-label="Mis protocolos"></select>
        <button id="nuevoPlan" class="b">Caso nuevo</button></div>
        <dialog id="dialogoPlan">
          <label for="tituloPlan">Nombre del protocolo</label>
          <input id="tituloPlan" maxlength="64" placeholder="Ej. Lenguaje, protocolo breve">
          <p class="nota">Se guarda en este equipo. Evita datos identificables.</p>
          <div class="fila"><button id="cancelarPlan" class="b">Cancelar</button>
            <button id="confirmarPlan" class="b prim">Guardar</button></div>
        </dialog>""")
        html = cambiar(html, r'<button class="b" id="bHoja">', """<button class="b" id="guardarPlan">Guardar como protocolo…</button>
      <button class="b" id="borrarPlan" disabled>Eliminar este protocolo</button>
      <button class="b" id="bDemo3D" title="Estudio público con lesión simulada">Ver la demostración en 3D</button>
      <button class="b" id="bHoja">""")
        html = html.replace('id="bSerie"', 'id="bSerie" hidden')
        html = cambiar(html, r' Si además conecta la caja por USB serie.*?</p>', '</p>')
        html = html.replace(" Gris: teclado. Verde: hardware.", "")
        html = html.replace("Haga 2 corridas", "Valore repetir la corrida")
        html = cambiar(html, r'<div id="fmri"></div>', '<p class="nota">La potencia es una estimación del modelo de diseño de la suite.</p>\n    <div id="fmri"></div>')
    else:
        html = cambiar(html, r'<button class="b quieto" id="bDemo" hidden>', '<button class="b quieto" id="bDemo3D" title="Estudio público con lesión simulada">Ver demostración en 3D</button>\n    <button class="b quieto" id="bDemo" hidden>')
        html = cambiar(html, r'<button class="b prim" id="bAbrir">',
                       '<button class="b prim" id="bEstudio3D" hidden>Ver estudio en 3D</button>'
                       '<button class="b" id="bAbrir">')
        html = cambiar(html, r'(?s)let srv = JSON.parse.*?(?=// ---------- corridas guardadas)',
                       (AQUI / "servidor.js").read_text() + "\n")
        html = cambiar(html, r'(?s)  const url = base\(\) \+ e.reporte_url;.*?(?=  \$\("bZip"\))',
                       '  $("bAbrir").onclick = () => parent.proyeccion.informe(caso);\n'
                       '  window.habilitarEstudio3D(caso);\n')
        html = cambiar(html, r'(?s)  const v = \$\("visor"\);.*?v.hidden = false;', "")
        html = cambiar(html, r'(?s)if \(base\(\) && .*?(?=</script>)', 'revisar();\n')
        html = html.replace("Abrir reporte en otra pestaña", "Abrir reporte")
        html = cambiar(html, r'"Aquí verás el avance y después el reporte."', '"Al analizar se envían a la Spark las series elegidas y los eventos de cada corrida. El reporte se abre en su propia ventana."')
        html = cambiar(html, r'document.querySelector\("header nav a\[target=consola\]"\).click\(\)', 'parent.document.getElementById("irParadigmas").click()')
        html = cambiar(html, r'"BOLD de «" \+ r.nombre \+ "»"', '"BOLD de " + nombreCorrida(r)')
        html = cambiar(html, r'(?m)^\$\("bLimpiar"\)\.onclick = .*$', '$("bLimpiar").onclick = limpiarCorridas;')
        html = html.replace("Quitar corridas viejas", "Quitar las no seleccionadas")
        html = html.replace('d.querySelector("b").textContent = r.nombre;',
                            'd.querySelector("b").textContent = nombreCorrida(r);')
        html = html.replace("en este navegador", "en este equipo")
        html = html.replace('placeholder="http://servidor:8790"', 'placeholder="IP de Tailscale"')
        html = cambiar(html, r'(?s)(?<=</b></span></summary>\n)      <label class="c">Dirección', """      <p class="nota" id="srvAyuda">Conecta Tailscale y escribe la IP de la Spark. La clave se usa solo durante esta sesión.</p>
      <button class="b" id="bPersonal" hidden>Reconectar mi Spark</button>
      <label class="c">Dirección""")
        html = html.replace('id="bConectar">Conectar</button>', 'id="bConectar">Conectar</button>'
                            '<button class="b" id="bDesconectar" hidden>Desconectar</button>')
        html = html.replace('<div class="serie" id="sLesion">', """<details id="revisionOpcional"><summary>Opciones de análisis en la Spark</summary>
          <label><input type="checkbox" id="postMP"> MP-PCA antes del análisis BOLD</label>
          <label><input type="checkbox" id="postMRIQC"> Ejecutar MRIQC e incluir sus métricas</label>
          <label><input type="checkbox" id="postCorteza"> FastSurfer para la corteza del T1 actual</label>
          <p class="nota">Estos cálculos pueden añadir varios minutos. MP-PCA cambia los datos de entrada del GLM.</p>
          </details><div class="serie" id="sLesion">""")
        html = html.replace('const cuerpo = { etiqueta:', '''const cuerpo = { mppca: $("postMP").checked,
      mriqc:$("postMRIQC").checked, corteza:$("postCorteza").checked,
      previa_revisada:window.mascaraRegistrada?.() || false, etiqueta:''')
        html = html.replace('sin él no se corrige el tiempo de corte y el reporte lo dice.',
                            'si falta, el GLM de tareas añade derivadas temporales y el reporte indica que no se corrigió el tiempo de corte.')
        html = html.replace('  const falta = [];', '  controlesServidor();\n  const falta = [];')
        html = html.replace('    $("pacsNota").textContent = "Enviando…";',
                            '    if (!confirm("¿Enviar los DICOM de este caso al PACS configurado?")) return;\n'
                            '    $("pacsNota").textContent = "Enviando…";')
    return html


def preparar(base):
    if base == RAIZ or RAIZ in base.parents:
        raise ValueError("Usa una carpeta de salida fuera del repositorio")
    app = base / "app"
    web = app / "web"
    web.mkdir(parents=True)
    for f in ["package.json", "cargador.cjs", "paquetes.cjs", "principal.cjs", "puente.cjs", "analisis.cjs", "actualizar.cjs"]:
        shutil.copyfile(AQUI / f, app / f)
    shutil.copyfile(RAIZ / "LICENSE", app / "LICENSE")
    for f in ["proyeccion.js", "ensayos.js", "escritorio.css", "suite.js", "actualizar.js", "modulos.css",
              "topografia.js", "topografia.css", "motor_3d.js", "estudio3d.js", "estudio3d.css", "revision_rm.js", "revision_rm.css"]:
        shutil.copyfile(AQUI / f, web / f)
    CON_VOZ = (WEB / "voz_elo.js").is_file()  # las grabaciones de Elo no van en el repositorio
    # Lista explícita. No se copian respaldos, otros sitios ni configuración del servidor.
    for f in ["tema.js", "tema.css", "base.css", "elo.css", "elo.js", "guia_elo.js", "sesion.css", "marca.js", "comun.js", "lumina.js", "editor.js", "almacen.js",
              "paradigmas.js", "paradigmas_clinicos.js", "copiloto_reglas.js", "equipo.js", "rutina.js", "motor_diseno.js",
              "atlas.js", "atlas_visor.js", "atlas_datos.js", "atlas.css", "FreeSurfer.txt",
              "fuentes/atkinson.css", "fuentes/hanken.css", "fuentes/OFL.txt",
              "marca/favicon.svg", "marca/app-192.png", "marca/app-512.png",
              *(["voz_elo.js", *(str(x.relative_to(WEB)) for x in sorted((WEB / "voz").glob("*.mp3")))] if CON_VOZ else []),
              *("marca/rc/" + n + ".png" for n in ["anillo", "anillo2", "cerebro", "deco", "disco", "letras"])]:
        (web / f).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(WEB / f, web / f)
    for pagina in ("index", "paciente", "copiloto", "analisis"):
        html = (WEB / (pagina + ".html")).read_text()
        html = re.sub(r'(?m)^.*<script src="nav_dock.js"></script>.*$', "", html)
        if not CON_VOZ:
            html = html.replace('<script src="voz_elo.js"></script>\n', "")
        if pagina == "index":
            html = consola(html)
        elif pagina == "paciente":
            html = cambiar(html, r'\(ev\) => alMensaje\(ev.data \|\| \{\}\)',
                           '(ev) => { if (ev.source === window.opener && ev.origin === location.origin) alMensaje(ev.data || {}); }')
        else:
            html = modulo(html, pagina)
        # Sin permiso para ejecutar scripts en línea, incluso en contenido importado.
        codigo, = re.findall(r"(?s)<script>(.*?)</script>", html)
        html = cambiar(html, r"(?s)<script>.*?</script>", f'<script src="{pagina}.js"></script>')
        (web / (pagina + ".js")).write_text(codigo)
        (web / (pagina + ".html")).write_text(html)


if __name__ == "__main__":
    preparar(Path(sys.argv[1]).resolve())
