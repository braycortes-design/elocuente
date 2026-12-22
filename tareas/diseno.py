"""Contrato de tiempo y contrastes de las corridas de bloques de Elocuente."""
import csv
import math
import re


def tr_segundos(img, meta, consola=None):
    """El TR que usará AFNI debe coincidir con el de los eventos y el JSON."""
    if len(img.shape) != 4 or img.shape[3] < 6:
        raise ValueError("Se necesita un BOLD 4D con más de cinco volúmenes para el control de calidad.")
    if "VolumeTiming" in meta:
        raise ValueError("VolumeTiming requiere otro modelo. Esta cadena usa un TR constante.")
    unidad = img.header.get_xyzt_units()[1]
    escala = {"sec": 1, "msec": 1e-3, "usec": 1e-6}.get(unidad)
    if escala is None:
        raise ValueError("Falta una unidad de tiempo válida en el NIfTI. Verificar la conversión.")
    tr = float(img.header.get_zooms()[3]) * escala
    if not math.isfinite(tr) or tr <= 0:
        raise ValueError("TR del NIfTI inválido.")
    for fuente, valor in [("JSON", meta.get("RepetitionTime")), ("consola", consola)]:
        if valor is not None and not math.isclose(tr, float(valor), rel_tol=0.0001, abs_tol=0.0001):
            raise ValueError(f"TR incompatible entre NIfTI ({tr:g} s) y {fuente} ({valor} s). "
                             "Verificar serie, unidades y tiempos antes de modelar.")
    return tr


def cortes_afni(img, meta, tr):
    """Normaliza los tiempos BIDS al orden de índices k que recibe 3dTshift."""
    if "SliceTiming" not in meta:
        return None
    eje = meta.get("SliceEncodingDirection", "k")
    if eje not in ("k", "k-") or img.header.get_dim_info()[2] not in (None, 2):
        raise ValueError("El bloque tshift de Elocuente requiere cortes sobre el eje k. Verificar orientación.")
    st = meta["SliceTiming"]
    if not isinstance(st, list) or len(st) != img.shape[2] or not all(0 <= float(t) < tr for t in st):
        raise ValueError("SliceTiming requiere un tiempo en segundos por corte, desde cero y menor al TR.")
    return list(map(float, st[::-1] if eje == "k-" else st))


def leer_eventos(ruta, segundos):
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f, delimiter="\t"))
    if not filas:
        raise ValueError("events.tsv vacío. Se necesita al menos un bloque de tarea.")
    for k, fila in enumerate(filas, 2):
        try:
            inicio, dur = float(fila["onset"]), float(fila["duration"])
            tipo = (fila["trial_type"] or "").strip()
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"events.tsv, fila {k}. Revisar onset, duration y trial_type.") from exc
        if not tipo or tipo.lower() == "n/a" or not math.isfinite(inicio) or not math.isfinite(dur) or dur <= 0:
            raise ValueError(f"events.tsv, fila {k}. Este modelo requiere bloques con nombre y duración positiva finita.")
        # BIDS permite onsets negativos. Un bloque que termina antes del primer volumen
        # debe revisarse por separado (entrenamiento, referencia temporal o dummies).
        if inicio + dur <= 0 or inicio >= segundos or inicio + dur > segundos + 0.002:
            raise ValueError(f"events.tsv, fila {k}. Bloque fuera de la adquisición de {segundos:g} s. "
                             "Revisar el primer volumen guardado y si la corrida se interrumpió.")
        fila.update(onset=str(inicio), duration=str(dur), trial_type=tipo)
    return sorted(filas, key=lambda f: float(f["onset"]))


def condiciones(eventos, nombres):
    salida = []
    for t in dict.fromkeys(e["trial_type"] for e in eventos):
        nombre = nombres.get(t) or t
        lab = re.sub(r"[^A-Za-z0-9_]", "_", nombre).lower()
        if not lab.strip("_") or any(c["lab"] == lab for c in salida):
            raise ValueError(f"Etiqueta de condición vacía o repetida tras normalizar {nombre!r}. Revisar nombres.")
        salida.append(dict(tipo=t, lab=lab, nombre=nombre))
    return salida


def contrastes(conds):
    """Un mismo plan para GLT, coeficientes t, Nilearn, figuras y visor."""
    control = [c for c in conds if c["tipo"].lower().startswith("control")]
    plan = []
    for c in conds:
        if c in control:
            continue
        pesos = {c["lab"]: 1.0}
        pesos.update({o["lab"]: -1 / len(control) for o in control})
        clave = c["lab"] + ("_vs_control" if control else "")
        if control and any(o["lab"] == clave for o in conds):
            raise ValueError(f"La etiqueta {clave} coincide con un contraste. Revisar nombres.")
        plan.append(dict(cond=c["tipo"], lab=c["lab"], nombre=c["nombre"], pesos=pesos,
                         referencia=[o["tipo"] for o in control] or ["basal implícita"],
                         subbrick=f"{clave}#0_Tstat"))
    if not plan:
        raise ValueError("No hay tarea que contrastar. El prefijo control identifica los bloques de comparación.")
    return plan


def revisar_pulsos(sinc, n, tr):
    """Compara un registro HID con el modelo local de un pulso por volumen guardado."""
    sinc = sinc or {}
    pulsos = sinc.get("pulsos") or []
    def resultado(estado, motivo, **datos):
        return dict(estado=estado, detalle=motivo, recibidos=len(pulsos), esperados=n, **datos)
    if sinc.get("detenida"):
        return resultado("no cumple", "corrida interrumpida")
    if sinc.get("simulada") or any(p.get("origen") == "simulado" for p in pulsos):
        return resultado("no cumple", "simulación, sin sincronía verificada con el equipo")
    if any(str(p.get("origen")).startswith("manual") for p in pulsos):
        return resultado("no cumple", "inicio manual, verificar el cero de events.tsv")
    if not pulsos or any(p.get("origen") not in ("teclado", "consola", "lumina_usb") for p in pulsos):
        return resultado("sin dato", "sin registro de tiempos y procedencia del trigger")
    if len(pulsos) != n or sinc.get("triggers", n) != n:
        return resultado("no cumple", f"{len(pulsos)} pulsos para {n} volúmenes, revisar dummies y pulsos perdidos")
    tiempos = [float(p["t"]) for p in pulsos]
    if not all(math.isfinite(t) for t in tiempos) or any(b <= a for a, b in zip(tiempos, tiempos[1:])):
        return resultado("no cumple", "tiempos no finitos, duplicados o desordenados")
    error = max(abs(t - i * tr) for i, t in enumerate(tiempos))
    # Tolerancia operativa, no criterio de consenso ni medición de latencia óptica.
    return resultado("cumple" if error <= 0.1 else "no cumple",
                     f"{n} pulsos{'' if any(p['origen'] == 'lumina_usb' for p in pulsos) else ' HID'}, desviación máxima respecto a i × TR de {error:.3f} s (tolerancia local 0.1 s)",
                     desviacion_max_s=round(error, 5))


def numero_afni(revision, clave):
    """Una advertencia puede preceder en la misma línea al escalar solicitado en ss_review."""
    for parte in reversed(revision.get(clave, "").split()):
        try:
            valor = float(parte)
        except ValueError:
            continue
        if math.isfinite(valor):
            return valor
    return None
