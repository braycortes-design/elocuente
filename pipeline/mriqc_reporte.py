"""Lectura de IQMs de MRIQC y copia de sus fuentes al reporte, sin recalcularlas."""
from datetime import datetime
import json
import math
from pathlib import Path
import re
import shutil


DOCUMENTACION = "https://mriqc.readthedocs.io/en/24.0.2/iqms/bold.html"
IMPLEMENTACION = "https://github.com/nipreps/mriqc/blob/24.0.2/mriqc/interfaces/functional.py"
DEFINICIONES = [
    {"clave": "tsnr", "nombre": "tSNR (MRIQC)", "unidad": "adimensional",
     "descripcion": "Mediana cerebral de la media temporal dividida por la desviación temporal, tras la corrección de movimiento de MRIQC.",
     "referencia": DOCUMENTACION},
    {"clave": "fd_mean", "nombre": "FD medio", "unidad": "mm",
     "descripcion": "Promedio del desplazamiento entre volúmenes calculado por MRIQC a partir de sus parámetros de movimiento.",
     "referencia": DOCUMENTACION},
    {"clave": "fd_perc", "nombre": "Volúmenes con FD sobre el umbral", "unidad": "%",
     "descripcion": "Porcentaje respecto a la serie analizada por MRIQC; el umbral se lee de provenance.settings.fd_thres.",
     "referencia": IMPLEMENTACION},
    {"clave": "dvars_std", "nombre": "DVARS estandarizado", "unidad": "adimensional",
     "descripcion": "Promedio del cambio temporal de intensidad estandarizado, calculado por MRIQC con Nipype tras corregir movimiento.",
     "referencia": DOCUMENTACION},
    {"clave": "aor", "nombre": "Fracción de atípicos (AOR)", "unidad": "fracción",
     "descripcion": "Fracción media de vóxeles atípicos por volumen, obtenida por MRIQC con AFNI 3dToutcount.",
     "referencia": DOCUMENTACION},
    {"clave": "aqi", "nombre": "Índice de calidad (AQI)", "unidad": "adimensional",
     "descripcion": "Promedio de uno menos la correlación de Spearman con el volumen mediano, obtenido con AFNI 3dTqual.",
     "referencia": DOCUMENTACION},
    {"clave": "gsr_y", "nombre": "Fantasma en eje y (GSR)", "unidad": "razón",
     "descripcion": "Razón de señal del fantasma respecto al cerebro en el eje y de MRIQC; revisar su correspondencia con la codificación de fase.",
     "referencia": DOCUMENTACION},
    {"clave": "fwhm_avg", "nombre": "Suavidad intrínseca (FWHM)", "unidad": "vóxeles",
     "descripcion": "Promedio de las estimaciones espaciales x, y, z de AFNI, divididas por el tamaño de vóxel. No es el suavizado aplicado al GLM.",
     "referencia": IMPLEMENTACION},
]
CLAVES = tuple(d["clave"] for d in DEFINICIONES)
DESCRIPCION = ("Métricas del procesamiento independiente de MRIQC, copiadas de sus archivos de salida. "
               "No equivalen al tSNR ni a la censura del GLM de Elocuente y no determinan por sí solas la validez del estudio.")


def _numero(valor):
    try:
        return valor if isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor) else None
    except OverflowError:
        return None


def _nombre_bold(valor):
    if not isinstance(valor, str):
        return None
    nombre = Path(valor).name
    for sufijo in (".nii.gz", ".nii", ".json", ".html"):
        if nombre.endswith(sufijo):
            nombre = nombre[:-len(sufijo)]
            break
    if nombre.endswith("_bold"):
        nombre = nombre[:-5]
    return nombre if re.fullmatch(r"[A-Za-z0-9_-]+", nombre) else None


def _version(valor):
    return valor.removeprefix("MRIQC ") if isinstance(valor, str) and re.fullmatch(r"(?:MRIQC )?[A-Za-z0-9.+_-]{1,80}", valor) else None


def _guardar(ruta, contenido):
    """Respalda sólo cuando va a reemplazar un archivo cuyo contenido cambió."""
    if ruta.is_file():
        if ruta.read_bytes() == contenido:
            return
        marca = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        shutil.copy2(ruta, ruta.with_name(ruta.name + ".bak_mriqc_" + marca))
    temporal = ruta.with_name(ruta.name + ".tmp_mriqc")
    temporal.write_bytes(contenido)
    temporal.replace(ruta)


def _archivo_local(base, relativo, extension):
    if not isinstance(relativo, str):
        return None
    ruta = Path(relativo)
    if ruta.is_absolute() or ".." in ruta.parts or "\\" in relativo or ruta.suffix != extension:
        return None
    candidato = base / ruta
    try:
        if candidato.is_file() and candidato.resolve().is_relative_to(base.resolve()):
            return candidato
    except OSError:
        pass
    return None


def _leer(ruta):
    with ruta.open(encoding="utf-8") as archivo:
        datos = json.load(archivo)
    if not isinstance(datos, dict):
        raise ValueError("el JSON no contiene un objeto")
    return datos


def _nombres_series(corridas):
    pares = corridas.items() if isinstance(corridas, dict) else (
        (c.get("bold"), c.get("serie")) for c in (corridas or []) if isinstance(c, dict))
    nombres, sin_identificador = {}, []
    for bold, serie in pares:
        nombre = _nombre_bold(bold)
        serie = serie if isinstance(serie, str) and serie else "sin nombre"
        if nombre:
            nombres[nombre] = serie
        else:
            sin_identificador.append(serie)
    return nombres, sin_identificador


def preparar_mriqc(carpeta_mriqc, carpeta_datos_reporte=None, corridas=None):
    """Devuelve un bloque JSON y, si se indica destino, fuentes relativas a ``datos/``.

    ``corridas`` admite un mapa nombre BIDS -> nombre visible o [{bold, serie}].
    La asociación siempre usa el nombre BIDS; nunca el orden de las corridas.
    Los JSON copiados son extractos con las métricas y procedencia conocidas,
    sin metadatos DICOM ni rutas de la máquina. Los HTML son los de MRIQC.
    """
    resultado = {"estado": "no_disponible", "versiones": [], "descripcion": DESCRIPCION,
                 "definiciones": DEFINICIONES, "corridas": [], "avisos": []}
    if not carpeta_mriqc or not Path(carpeta_mriqc).is_dir():
        resultado["avisos"].append("MRIQC no se ha ejecutado para este caso o su carpeta no está disponible.")
        return resultado
    base = Path(carpeta_mriqc)
    nombres, sin_identificador = _nombres_series(corridas)
    for serie in sin_identificador:
        resultado["avisos"].append(f"La corrida {serie} no registra su identificador BIDS; no se puede comprobar su correspondencia con MRIQC.")
    fuentes = {}
    originales = sorted(set(base.glob("sub-*/func/*_bold.json")) |
                        set(base.glob("sub-*/ses-*/func/*_bold.json")))
    for ruta in originales:
        relativa = ruta.relative_to(base).as_posix()
        nombre = _nombre_bold(ruta.name)
        if not nombre or not _archivo_local(base, relativa, ".json"):
            resultado["avisos"].append("Se omitió una fuente MRIQC fuera de su carpeta o con nombre no válido.")
            continue
        try:
            datos = _leer(ruta)
        except (OSError, ValueError, UnicodeError):
            resultado["avisos"].append(f"No se pudo leer el JSON de MRIQC de {nombre}.")
            continue
        if nombre in fuentes:
            resultado["avisos"].append(f"Hay más de un JSON para {nombre}; se conserva el primero y requiere revisión.")
            continue
        fuentes[nombre] = (datos, relativa, False, {})

    # Compatibilidad con los resúmenes anteriores cuando falta el JSON original.
    resumen = _archivo_local(base, "mriqc_resumen.json", ".json")
    if resumen:
        try:
            legado = _leer(resumen)
            filas = legado.get("corridas", [])
            if not isinstance(filas, list):
                raise ValueError("corridas no es una lista")
            for i, fila in enumerate(filas):
                if not isinstance(fila, dict):
                    continue
                nombre = _nombre_bold(fila.get("corrida"))
                if nombre and nombre not in fuentes:
                    datos = dict(fila)
                    fuente = f"mriqc_resumen.json#corridas/{i}"
                    fuentes_metricas = {}
                    if isinstance(fila.get("metricas"), list):
                        for j, metrica in enumerate(fila["metricas"]):
                            if isinstance(metrica, dict) and metrica.get("clave") in CLAVES:
                                clave = metrica["clave"]
                                datos[clave] = metrica.get("valor")
                                fuentes_metricas[clave] = f"{fuente}/metricas/{j}/valor"
                    datos["version"] = fila.get("version") or legado.get("version")
                    fuentes[nombre] = (datos, fuente, True, fuentes_metricas)
        except (OSError, ValueError, UnicodeError):
            resultado["avisos"].append("No se pudo leer mriqc_resumen.json; se usan los JSON originales disponibles.")

    destino = Path(carpeta_datos_reporte) / "mriqc" if carpeta_datos_reporte else None
    if destino and fuentes:
        destino.mkdir(parents=True, exist_ok=True)
    for i, (nombre, (datos, fuente, es_resumen, fuentes_metricas)) in enumerate(sorted(fuentes.items()), 1):
        avisos = []
        procedencia = datos.get("provenance")
        procedencia = procedencia if isinstance(procedencia, dict) else {}
        ajustes = procedencia.get("settings")
        ajustes = ajustes if isinstance(ajustes, dict) else {}
        version = _version(procedencia.get("version")) or (_version(datos.get("version")) if es_resumen else None)
        umbral = _numero(ajustes.get("fd_thres"))
        if es_resumen and umbral is None:
            umbral = _numero(datos.get("fd_umbral_mm"))
        if umbral is not None and umbral < 0:
            umbral = None
        if not version:
            avisos.append("La fuente no registra la versión de MRIQC.")
        if es_resumen:
            avisos.append("Sólo se conserva el resumen: sus valores pueden estar redondeados y la versión declarada no se ha cotejado con el JSON original.")
        if umbral is None:
            avisos.append("La fuente no registra el umbral de FD; no se presupone 0.2 mm.")
        if nombres and nombre not in nombres:
            avisos.append("No se pudo asociar esta salida con una corrida del reporte mediante su nombre BIDS.")
        metricas = []
        for definicion in DEFINICIONES:
            clave = definicion["clave"]
            valor = _numero(datos.get(clave))
            metrica = {**definicion, "valor": valor,
                       "fuente": fuentes_metricas.get(clave, f"{fuente}{'/' if es_resumen else '#'}{clave}")}
            if clave == "fd_perc":
                metrica["nombre"] = f"Volúmenes con FD > {umbral:g} mm" if umbral is not None else "Volúmenes con FD sobre umbral no registrado"
            metricas.append(metrica)
            if valor is None:
                avisos.append(f"{clave}: sin dato numérico finito en la fuente.")
        html = _archivo_local(base, f"{nombre}_bold.html", ".html")
        if not html and es_resumen:
            html = _archivo_local(base, datos.get("html"), ".html")
        if not html:
            avisos.append("No está disponible el HTML original de MRIQC.")
        fila = {"corrida": nombre, "serie": nombres.get(nombre, nombre), "version": version,
                "fuente": fuente, "json": None, "html": None, "fd_umbral_mm": umbral,
                "metricas": metricas, "avisos": avisos}
        if not destino and html:
            fila["html"] = html.relative_to(base).as_posix()
        if destino:
            extracto = {"fuente": fuente, "tipo": "extracto de métricas y procedencia",
                        "fuentes": {m["clave"]: m["fuente"] for m in metricas},
                        "provenance": {"version": version, "software": "MRIQC", "settings": {"fd_thres": umbral}},
                        **{m["clave"]: m["valor"] for m in metricas}}
            _guardar(destino / f"corrida-{i}.json", json.dumps(extracto, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8"))
            fila["json"] = f"mriqc/corrida-{i}.json"
            if html:
                _guardar(destino / f"corrida-{i}.html", html.read_bytes())
                fila["html"] = f"mriqc/corrida-{i}.html"
        resultado["corridas"].append(fila)
    for nombre in sorted(set(nombres) - set(fuentes)):
        resultado["avisos"].append(f"Sin resultado MRIQC para la corrida {nombres[nombre]} ({nombre}).")
    resultado["versiones"] = sorted({c["version"] for c in resultado["corridas"] if c["version"]})
    hay_datos = any(m["valor"] is not None for c in resultado["corridas"] for m in c["metricas"])
    if hay_datos:
        resultado["estado"] = "parcial" if resultado["avisos"] or any(c["avisos"] for c in resultado["corridas"]) else "disponible"
    else:
        resultado["avisos"].append("No hay métricas MRIQC disponibles para mostrar.")
    return resultado


def actualizar_mriqc_reporte(caso, corridas=None):
    """Actualiza sólo el bloque MRIQC de un reporte ya generado; devuelve si existe."""
    caso = Path(caso)
    resumen = caso / "reporte" / "datos" / "resumen.json"
    if not resumen.is_file():
        return False
    datos = _leer(resumen)
    if corridas is None:
        entradas = caso / "para_reporte.json"
        if entradas.is_file():
            try:
                corridas = _leer(entradas).get("resumenes")
            except (OSError, ValueError, UnicodeError):
                pass
    datos["mriqc"] = preparar_mriqc(caso / "mriqc", resumen.parent, corridas)
    _guardar(resumen, json.dumps(datos, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8"))
    indice = caso / "reporte" / "index.html"
    plantilla = Path(__file__).resolve().parents[1] / "demo" / "reporte" / "index.html"
    if indice.is_file() and plantilla.is_file():
        _guardar(indice, plantilla.read_bytes())
    return True
