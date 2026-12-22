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
    texto = cambiar(texto, r'(?s)  <a href="copiloto.html".*?</a>\s*<a href="analisis.html".*?</a>',
                    """  <nav aria-label="Secciones">
    <button id="irProtocolo" data-vista="protocolo">Prequirúrgico</button>
    <button id="irParadigmas" data-vista="paradigmas" aria-current="page">Paradigmas</button>
    <button id="irPostproceso" data-vista="postproceso">Postproceso</button>
  </nav>""")
    texto = cambiar(texto, r'(?m)^.*<a href="analisis.html".*$',
                    '    `<p><button class="b" id="abrirPost">Revisar corridas en Postproceso</button></p>` +')
    texto = cambiar(texto, r'<main>', '<main id="paradigmas">')
    texto = cambiar(texto, r'</main>', """</main>
<iframe hidden id="protocolo" title="Copiloto prequirúrgico"></iframe>
<iframe hidden id="postproceso" title="Postproceso"></iframe>""")
    texto = cambiar(texto, r'<span id="conexion".*?</span>', "")
    texto = cambiar(texto, r'<div id="estadoTxt">', '<div id="conexion" class="no"></div><div id="estadoTxt">')
    texto = cambiar(texto, r'(?s)<details id="ayudaInstalacion">.*?</details>', "")
    texto = cambiar(texto, r'(?m)^.*rel="manifest".*$', "")
    texto = cambiar(texto, r'<script src="instalacion.js" defer></script>', "")
    texto = cambiar(texto, r'</head>', '<link rel="stylesheet" href="escritorio.css">\n</head>')
    texto = cambiar(texto, r'(?s)// ---------- splash .*?(?=// ---------- arranque)',
                    (AQUI / "arranque.js").read_text() + "\n")
    texto = cambiar(texto, r'</h1>', '</h1>\n  <span class="firma">by RadCortex</span>')
    texto = cambiar(texto, r'(?m)^.*<div id="avisoBase".*$', "")
    texto = cambiar(texto, r'<div class="pestanas">', """<div id="avisoBase" hidden>
      <h2>Instrucciones para el paciente</h2>
      <button class="b chico" id="bDuplicar2">Duplicar y editar</button>
      <p id="consigna"></p>
    </div>
    <div class="pestanas">""")
    texto = cambiar(texto, r'\$\("avisoBase"\).hidden = !p.base;',
                    '$("avisoBase").hidden = !p.base; $("consigna").textContent = p.instrucciones || "";')
    texto = cambiar(texto, r'cambiarPestana\("editor"\); montarEditor\(\); pintarTodo\(\); pintarConexion\(\);',
                    'cambiarPestana(actual().base ? "tabla" : "editor"); montarEditor(); pintarTodo(); pintarConexion();')
    texto = cambiar(texto, r'dinámicas a programar en el Philips', 'dinámicas según el TR')
    texto = cambiar(texto, r'(?s)<h2>Corrida</h2>.*?(?=<div class="fila" id="filaCompleta")',
        """<h2>Pantalla del paciente</h2>
    <label id="seleccion" hidden>Proyector<select id="destino"></select></label>
    <div class="fila">
      <button class="b prim" id="bProyectar" disabled>Proyectar</button>
      <button class="b" id="bAbrir">Abrir en ventana</button>
    </div>
    """)
    texto = cambiar(texto, r'(?s)// ---------- proyección sin arrastrar ventanas.*?(?=window.addEventListener\("message")', "")
    texto = cambiar(texto, r'(?s)let cast = null;.*?(?=function cargarEnPantalla)',
                    'const castActiva = () => false;\nfunction enviar(m) { if (pac && !pac.closed) pac.postMessage(m, location.origin); }\n')
    texto = cambiar(texto, r'(?m)^.*src="paradigmas_clinicos.js".*$',
                    '<script src="paradigmas_clinicos.js"></script>\n<script src="ensayos.js"></script>')
    texto = cambiar(texto, r'ej = base\(\).filter\(\(p\) => !p.clinico\);', """ej = base().filter((p) => !p.clinico && !p.ensayo);
  l.insertAdjacentHTML("beforeend", '<div class="grupo-l">Ensayos fuera del resonador</div>');
  base().filter(p => p.ensayo).forEach(p => l.appendChild(boton(p)));""")
    texto = texto.replace("en este navegador", "en este equipo").replace("Sin pantalla", "Sin proyección")
    return cambiar(texto, r'</body>', '<script src="proyeccion.js"></script>\n<script src="suite.js"></script>\n</body>')


def modulo(html, pagina):
    html = cambiar(html, r'</head>', '<link rel="stylesheet" href="modulos.css">\n<link rel="stylesheet" href="estudio3d.css"><link rel="stylesheet" href="revision_rm.css">\n</head>')
    html = cambiar(html, r'(?s)<header>.*?<div class="der">', '<header><div class="der">')
    html = cambiar(html, r'<header><div class="der">', '<header><div class="der"><button class="b chico" id="bDemo3D" title="Estudio público con lesión simulada">Demo 3D</button>')
    html = cambiar(html, r'</body>', '<script src="motor_3d.js"></script>\n<script src="estudio3d.js"></script><script src="revision_rm.js"></script>\n</body>')
    if pagina == "copiloto":
        html = cambiar(html, r'</head>', '<link rel="stylesheet" href="topografia.css">\n</head>')
        html = cambiar(html, r'<section id="centro">', '<section id="centro">\n    <div id="topografia"></div>')
        html = cambiar(html, r'<header>', '<header><span id="sparkPersonal" role="status" hidden></span>')
        html = cambiar(html, r'</body>', '<script src="topografia.js"></script>\n</body>')
        html = cambiar(html, r'(?s)function ajustesConsola\(tr\).*?(?=async function crearEnsayo)',
                       (AQUI / "protocolos.js").read_text() + "\n")
        html = cambiar(html, r'<h2>Caso</h2>', """<h2>Protocolos guardados</h2>
        <select id="misProtocolos" aria-label="Mis protocolos"></select>
        <div class="fila"><button id="nuevoPlan" class="b chico">Nuevo</button>
          <button id="guardarPlan" class="b chico">Guardar como…</button>
          <button id="borrarPlan" class="b chico" disabled>Eliminar</button></div>
        <dialog id="dialogoPlan">
          <label for="tituloPlan">Nombre del protocolo</label>
          <input id="tituloPlan" maxlength="64" placeholder="Ej. Lenguaje, protocolo breve">
          <p class="nota">Guarda los ajustes en este equipo. Evita datos identificables.</p>
          <div class="fila"><button id="cancelarPlan" class="b">Cancelar</button>
            <button id="confirmarPlan" class="b prim">Guardar</button></div>
        </dialog>
        <h2 class="grupo-c">Caso</h2>""")
        html = html.replace("Regiones que toca o rodea la lesión", "Topografía de la lesión")
        html = html.replace('id="bSerie"', 'id="bSerie" hidden')
        html = cambiar(html, r' Si además conecta la caja por USB serie.*?</p>', '</p>')
        html = html.replace(" Gris: teclado. Verde: hardware.", "")
        html = html.replace("Haga 2 corridas", "Valore repetir la corrida")
        html = html.replace("Descargar plan de procesamiento", "Descargar plan")
        html = html.replace("Imprimir hoja del técnico", "Hoja del técnico")
        html = html.replace("Imprimir guion del paciente", "Guion del paciente")
        html = html.replace('<h2 style="margin-top:16px">fMRI</h2>',
                            '<h2 style="margin-top:16px">Detalle de cada tarea</h2>'
                            '<p class="nota">Propuesta para revisión. Las estimaciones de potencia provienen del modelo de diseño de la suite.</p>')
    else:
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
        html = html.replace("Listo para analizar", "Preparar el análisis")
        html = cambiar(html, r'<div id="subTit">.*?</div>', """<div id="subTit">Revisa los registros de la consola y asocia cada corrida con su serie BOLD.</div>
        <div id="revision">
          <h2>Series del caso</h2>
          <div id="resumenSeries"></div>
          <p class="nota">Al pulsar «Analizar» se enviarán a la Spark las series seleccionadas y los eventos registrados. El reporte se abrirá en una ventana aparte.</p>
          <button class="b" id="verSeries">Elegir series</button>
          <button class="b" id="volverParadigmas">Ir a paradigmas</button>
        </div>""")
        html = cambiar(html, r'(?m)^\$\("bLimpiar"\)\.onclick = .*$', '$("bLimpiar").onclick = limpiarCorridas;')
        html = html.replace("Quitar corridas viejas", "Quitar las no seleccionadas")
        html = html.replace('d.querySelector("b").textContent = r.nombre;',
                            'd.querySelector("b").textContent = nombreCorrida(r);')
        html = html.replace("en este navegador", "en este equipo")
        html = html.replace('placeholder="http://servidor:8790"', 'placeholder="IP de Tailscale"')
        html = html.replace('<h2>Servidor de análisis</h2>', """<h2>Servidor de análisis</h2>
          <p class="nota" id="srvAyuda">Conecta Tailscale y escribe la IP de la Spark. La clave se usa solo durante esta sesión.</p>
          <button class="b" id="bPersonal" hidden>Reconectar mi Spark</button>""")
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
    for f in ["package.json", "principal.cjs", "puente.cjs", "analisis.cjs"]:
        shutil.copyfile(AQUI / f, app / f)
    shutil.copyfile(RAIZ / "LICENSE", app / "LICENSE")
    for f in ["proyeccion.js", "ensayos.js", "escritorio.css", "suite.js", "modulos.css",
              "topografia.js", "topografia.css", "motor_3d.js", "estudio3d.js", "estudio3d.css", "revision_rm.js", "revision_rm.css"]:
        shutil.copyfile(AQUI / f, web / f)
    # Lista explícita. No se copian respaldos, otros sitios ni configuración del servidor.
    for f in ["tema.js", "tema.css", "marca.js", "comun.js", "lumina.js", "editor.js", "almacen.js",
              "paradigmas.js", "paradigmas_clinicos.js", "copiloto_reglas.js", "equipo.js", "rutina.js", "motor_diseno.js",
              "atlas.js", "atlas_visor.js", "atlas_datos.js", "atlas.css", "FreeSurfer.txt",
              "fuentes/atkinson.css", "fuentes/OFL.txt",
              "marca/favicon.svg", "marca/app-192.png", "marca/app-512.png",
              *("marca/rc/" + n + ".png" for n in ["anillo", "anillo2", "cerebro", "deco", "disco", "letras"])]:
        (web / f).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(WEB / f, web / f)
    for pagina in ("index", "paciente", "copiloto", "analisis"):
        html = (WEB / (pagina + ".html")).read_text()
        html = re.sub(r'(?m)^.*<script src="nav_dock.js"></script>.*$', "", html)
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
