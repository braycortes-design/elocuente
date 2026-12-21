#!/usr/bin/env python3
"""Hoja de cumplimiento por caso: cada exigencia de las guías evaluada sola.

Fuentes (detalle en docs/investigacion_bold/NORMAS_BOLD.md): ACR–ASNR–SPR 2022/2023, OHBM (Voets 2025), ASFNR
(Black 2017), Dictado ASFNR 2011, AAN (Szaflarski 2017), ESNR (Bargalló 2020) y COBIDAS 2016.

Estados:
  cumple        se hizo y consta en el caso
  no cumple     no se hizo o no consta
  dispensada    no se hizo, con motivo escrito en caso.json ("dispensas": {"R09": "motivo"})
  no aplica     la exigencia no corresponde a este caso (p. ej. lenguaje sin tarea de lenguaje)
  sin dato      no hay información para decidir (p. ej. el DICOM no trae la intensidad de campo)

Ninguna exigencia bloquea el análisis: la hoja dice qué falta y por qué, para que el reporte sea auditable sin que
la herramienta sea estricta.
"""
import re

FUERZA = {"O": "obligatoria", "R": "recomendada", "P": "opcional"}


def evaluar(m, R, resumenes):
    """m: caso.json; R: datos del reporte (resumen.json en construcción); resumenes: los de para_reporte.json."""
    tareas = [r for r in resumenes if r.get("dominio") and r.get("dominio") != "reposo"]
    leng = [r for r in tareas if r["dominio"] == "lenguaje"]
    prot = [r.get("protocolo") or {} for r in tareas]
    des = [r.get("desempeno") or {} for r in tareas]
    res = [r.get("resumen") or {} for r in tareas]
    filas = []

    def regla(rid, etapa, texto, guias, fuerza, estado, detalle=""):
        filas.append({"id": rid, "etapa": etapa, "texto": texto, "guias": guias, "fuerza": FUERZA[fuerza],
                      "estado": estado, "detalle": detalle})

    def todos(xs, f):
        return bool(xs) and all(f(x) for x in xs)

    # Antes del estudio
    regla("R01", "Antes", "Indicación clínica documentada", "ACR, Dictado, OHBM", "O",
          "cumple" if (m.get("indicacion") or "").strip() or len((m.get("descripcion") or "")) > 20 else "no cumple",
          (m.get("indicacion") or m.get("descripcion") or "")[:120])
    regla("R02", "Antes", "Lateralidad manual registrada", "ACR, Dictado, OHBM", "O",
          "cumple" if m.get("mano_dominante") else "no cumple", m.get("mano_dominante") or "no se capturó")
    regla("R03", "Antes", "Paciente entrenado en las tareas antes de entrar", "ACR, OHBM, AAN, ESNR", "O",
          "no aplica" if not tareas else ("cumple" if todos(des, lambda d: d.get("entrenado")) else "no cumple"),
          f"{sum(1 for d in des if d.get('entrenado'))} de {len(des)} corridas")
    regla("R04", "Antes", "Se comprobó que ve y oye los estímulos dentro del equipo", "OHBM", "O",
          "cumple" if m.get("estimulos_comprobados") else "no cumple")

    # Equipo
    sinc = [r.get("revision_pulsos") or {} for r in tareas]
    estado = "no aplica" if not tareas else "sin dato"
    if any(x.get("estado") == "no cumple" for x in sinc):
        estado = "no cumple"
    elif todos(sinc, lambda x: x.get("estado") == "cumple"):
        estado = "cumple"
    regla("R05", "Equipo", "Registro de pulsos compatible con un trigger por volumen", "ACR, OHBM", "O", estado,
          ". ".join(x.get("detalle", "sin tiempos de la consola") for x in sinc))
    regla("R06", "Equipo", "Respuestas registradas con botonera", "ACR, OHBM", "R",
          "no aplica" if not tareas else ("cumple" if todos(des, lambda d: d.get("fuente") == "botonera") else "no cumple"),
          "se usa la observación del técnico" if any(d.get("hizo_tarea") for d in des) else "")

    # Adquisición
    campo = [p.get("campo_t") for p in prot if p.get("campo_t")]
    regla("R07", "Adquisición", "Campo de 1.5 T o más (3 T cuando se pueda)", "ACR, ASFNR, OHBM", "O",
          "sin dato" if not campo else ("cumple" if min(campo) >= 1.5 else "no cumple"),
          f"{min(campo):g} T" if campo else "")
    trs = [p.get("tr_s") for p in prot if p.get("tr_s")]
    regla("R08", "Adquisición", "TR de 3 s o menos", "ACR, OHBM", "R",
          "sin dato" if not trs else ("cumple" if max(trs) <= 3.0 + 1e-6 else "no cumple"), f"{max(trs):g} s" if trs else "")
    tes = [p.get("te_ms") for p in prot if p.get("te_ms")]
    regla("R09", "Adquisición", "TE de 20 a 50 ms", "ACR", "R",
          "sin dato" if not tes else ("cumple" if all(20 <= t <= 50 for t in tes) else "no cumple"),
          ", ".join(f"{t:g} ms" for t in sorted(set(tes))))
    vox = [max(p["voxel_mm"]) for p in prot if p.get("voxel_mm")]
    regla("R10", "Adquisición", "Vóxel de 3 mm o menos", "OHBM", "R",
          "sin dato" if not vox else ("cumple" if max(vox) <= 3.0 + 1e-3 else "no cumple"), f"{max(vox):g} mm" if vox else "")
    por_tarea = {}
    for r in tareas:
        por_tarea.setdefault(r.get("paradigma") or r["serie"], []).append(r)
    regla("R11", "Adquisición", "Varias corridas cortas por tarea en lugar de una larga", "OHBM", "R",
          "no aplica" if not tareas else ("cumple" if all(len(v) > 1 for v in por_tarea.values()) else "no cumple"),
          f"{len(tareas)} corridas para {len(por_tarea)} tareas")
    dist = [x.get("distorsion") or {} for x in res]
    regla("R12", "Adquisición", "Mapa de campo o fase invertida para corregir la distorsión", "OHBM", "O",
          "cumple" if todos(dist, lambda d: d.get("corregida")) else "no cumple",
          "AFNI blip con fase invertida" if todos(dist, lambda d: d.get("corregida")) else "el protocolo no trae dinámicas con la fase invertida")

    # Paradigmas
    dominios_leng = {(r.get("paradigma") or r["serie"]) for r in leng}
    regla("R13", "Paradigmas", "Al menos dos tareas de lenguaje distintas", "ACR, ASFNR, ESNR, OHBM", "R",
          "no aplica" if not leng else ("cumple" if len(dominios_leng) >= 2 else "no cumple"), f"{len(dominios_leng)} tareas")
    oracion = any(re.search(r"oraci|sentenc", f"{r.get('paradigma')} {r['serie']}", re.I) for r in leng)
    regla("R14", "Paradigmas", "Una tarea a nivel de oración", "OHBM", "R",
          "no aplica" if not leng else ("cumple" if oracion else "no cumple"))
    control = [any(t.lower().startswith("control") for t in r.get("tipos") or []) for r in leng]
    regla("R15", "Paradigmas", "Control activo en lugar de reposo", "OHBM", "R",
          "no aplica" if not leng else ("cumple" if all(control) else "no cumple"),
          f"{sum(control)} de {len(control)} tareas de lenguaje")

    # Preprocesamiento
    regla("R16", "Preproceso", "Corrección de movimiento y corregistro con la anatomía", "ACR, OHBM", "O",
          "cumple" if tareas else "no aplica", "AFNI volreg + lpc+ZZ")
    blur = m.get("blur", 4)
    regla("R17", "Preproceso", "Suavizado de 4 mm o menos (máximo 5)", "OHBM", "R",
          "cumple" if blur <= 4 else ("cumple" if blur <= 5 else "no cumple"), f"{blur} mm")
    regla("R18", "Preproceso", "Análisis en el espacio del paciente, sin normalizar a un atlas", "OHBM", "R", "cumple",
          "sólo las ROIs vienen del atlas")
    regla("R19", "Preproceso", "Máscara cerebral que no borre la lesión", "OHBM", "O",
          "cumple" if m.get("lesion") and m["lesion"] != "simulada" else "no cumple",
          "recorte perilesional de 15 mm" if m.get("lesion") else "sin lesión dibujada: FAST en todo el cerebro")
    st = [(r.get("resumen") or {}).get("slice_timing") or {} for r in tareas]
    regla("R20", "Preproceso", "Tiempo de corte declarado (corregido o no)", "COBIDAS", "R",
          "cumple" if tareas and all(st) else ("no aplica" if not tareas else "no cumple"),
          "corregido" if todos(st, lambda x: x.get("corregido")) else "declarado sin corregir")
    flips = [x.get("flip") for x in res if x.get("flip")]
    regla("R21", "Preproceso", "Integridad izquierda–derecha comprobada", "ESNR", "O",
          "sin dato" if not flips else ("cumple" if all(f == "NO_FLIP" for f in flips) else "no cumple"),
          "AFNI -check_flip: " + ", ".join(sorted(set(flips))) if flips else "")

    # Movimiento y calidad
    regla("R22", "Calidad", "Movimiento visible para el médico, por corrida", "ACR, Dictado, COBIDAS", "O",
          "cumple" if res else "no aplica", "; ".join(f"{x.get('movimiento_medio_mm', 0):.2f} mm" for x in res))
    regla("R23", "Calidad", "Movimiento ligado a la tarea revisado", "OHBM", "R",
          "cumple" if todos(res, lambda x: x.get("r_mov_tarea") is not None) else ("no aplica" if not res else "no cumple"),
          ", ".join(f"r {x['r_mov_tarea']:.2f}" for x in res if x.get("r_mov_tarea") is not None))
    regla("R24", "Calidad", "Desempeño de la tarea verificado y reportado", "ACR, Dictado, OHBM", "O",
          "no aplica" if not tareas else ("cumple" if todos(des, lambda d: d.get("hizo_tarea")) else "no cumple"),
          ", ".join(d.get("hizo_tarea") for d in des if d.get("hizo_tarea")) or "no se registró")
    regla("R25", "Calidad", "Criterio de censura declarado", "COBIDAS", "R", "cumple" if res else "no aplica",
          "> 0.3 mm o > 5 % de atípicos (criterio del centro)")

    # Análisis
    regla("R26", "Análisis", "Retrasos de la respuesta considerados (derivada o ICA)", "OHBM", "R",
          "cumple" if R.get("robustez") and any("derivada" in v for v in R["robustez"].get("variantes", [])) else "no cumple",
          "variante con derivada en el mapa de robustez" if R.get("robustez") else "")
    regla("R36", "Análisis", "Mapa comparado con y sin censura y con otro suavizado", "OHBM", "R",
          "cumple" if R.get("robustez") else "no cumple", "mapa de robustez con 6 variantes" if R.get("robustez") else "")
    regla("R27", "Análisis", "Varios umbrales revisados, incluido el mapa sin umbral", "ACR, OHBM, COBIDAS", "O",
          "no aplica" if not tareas else "sin dato",
          "La disponibilidad de mapas no documenta su revisión por el lector.")
    lat = R.get("lateralidad")
    regla("R28", "Análisis", "LI que combina varios umbrales", "OHBM", "R",
          "no aplica" if not leng else ("cumple" if lat else "no cumple"), "bootstrap ponderado (Wilke 2007)" if lat else "")
    regla("R29", "Análisis", "ROIs de lenguaje sin regiones no lingüísticas", "OHBM", "R",
          "no aplica" if not leng else "cumple", "frontal inferior y temporoparietal; sin prefrontal dorsolateral ni cíngulo")

    # Interpretación y reporte
    regla("R30", "Interpretación", "Zonas ciegas señaladas (caída de señal, tSNR bajo)", "OHBM, Dictado", "O",
          "cumple" if R.get("zonas") else "no cumple")
    regla("R31", "Interpretación", "Tractografía integrada", "OHBM, Dictado", "R",
          "cumple" if R.get("tractos") else "no cumple")
    bi = R.get("bisturi") or {}
    regla("R32", "Reporte", "Relación de cada activación con la lesión", "ACR, Dictado, OHBM", "O",
          "cumple" if bi.get("lesion") else "no cumple", "bisturí virtual" if bi.get("lesion") else "sin lesión")
    regla("R33", "Reporte", "Advertencia de que las distancias son aproximadas", "OHBM", "O",
          "cumple" if R.get("margen_aviso") else "no cumple")
    regla("R34", "Reporte", "Lateralización informada", "ACR, OHBM", "O",
          "no aplica" if not leng else ("cumple" if lat else "no cumple"))
    regla("R35", "Reporte", "DICOM con el mapa para neuronavegación", "OHBM", "R",
          "cumple" if R.get("dicom") else "no cumple", f"{len(R.get('dicom') or [])} series")

    disp = m.get("dispensas") or {}
    for f in filas:
        if f["estado"] == "no cumple" and disp.get(f["id"]):
            f["estado"] = "dispensada"; f["detalle"] = str(disp[f["id"]])[:200]
    cuenta = {}
    for f in filas:
        cuenta[f["estado"]] = cuenta.get(f["estado"], 0) + 1
    obligatorias = [f for f in filas if f["fuerza"] == "obligatoria" and f["estado"] not in ("no aplica", "sin dato")]
    return {"reglas": filas, "cuenta": cuenta,
            "obligatorias": {"total": len(obligatorias), "cumplen": sum(f["estado"] in ("cumple", "dispensada") for f in obligatorias)}}
