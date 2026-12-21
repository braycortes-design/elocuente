#!/usr/bin/env python3
"""Reporte estructurado prellenado, con el orden del dictado de la ASFNR (BOLD fMRI Dictation Guidelines, 2011) y
los elementos que piden la ACR y la OHBM: indicación, técnica, calidad, hallazgos, lateralidad, tractos, zonas ciegas,
limitaciones e impresión.

Es un borrador: lo escribe la herramienta con los números del caso y lo revisa y firma el neurorradiólogo. Las
limitaciones se escriben solas a partir de lo que falta o salió dudoso, para que no dependan de la memoria de nadie.
"""
from math import isfinite


def _n(x, d=1):
    return f"{x:.{d}f}".replace("-", "−")


def _li(x):
    if x is None or not isfinite(x):
        return "no evaluable"
    return ("+" if x >= 0 else "−") + f"{abs(x):.2f}"


def _distancia(e):
    if not e or e.get("dist_mm") is None:
        return ""
    if e["dist_mm"] <= 0:
        dentro = e.get("contacto_ml") or 0
        return "con superposición a la máscara de lesión" + (f" ({_n(dentro, 2)} mL)" if dentro >= 0.01 else "")
    return f"a unos {_n(e['dist_mm'])} mm de la máscara de lesión"


def _lista(xs):
    xs = [x for x in xs if x]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1] if xs else ""


def _protocolo(r, m):
    """El TR, el tamaño de vóxel y el suavizado pueden cambiar entre corridas."""
    p, s = r.get("protocolo") or {}, r["resumen"]
    partes = [p.get("equipo")]
    if p.get("campo_t"):
        partes.append(f"{p['campo_t']:g} T")
    tr = p.get("tr_s") or s.get("TR")
    if tr:
        partes.append(f"TR {tr:g} s")
    if p.get("te_ms"):
        partes.append(f"TE {p['te_ms']:g} ms")
    if p.get("voxel_mm"):
        partes.append("vóxel de " + "×".join(f"{v:g}" for v in p["voxel_mm"]) + " mm")
    if p.get("volumenes"):
        partes.append(f"{p['volumenes']} volúmenes adquiridos")
    if s.get("volumenes_quitados_inicio"):
        partes.append(f"{s['volumenes_quitados_inicio']} descartados al inicio")
    partes.append(f"suavizado de {s.get('blur_mm', m.get('blur', 4))} mm FWHM")
    if r.get("retroicor"):
        partes.append("regresión fisiológica RETROICOR por volumen")
    if r.get("mppca"):
        partes.append("reducción de ruido con MP-PCA")
    if (s.get("distorsion") or {}).get("corregida"):
        partes.append("corrección de distorsión con fase invertida")
    return f"- {r['serie']} ({', '.join(x for x in partes if x)})."


def _hallazgo(mp, e):
    """Un atlas ausente o sin región de tamaño suficiente no equivale a un mapa vacío."""
    reposo = mp.get("fuente") == "reposo"
    medida = "z" if reposo else "t"
    u = mp.get("umbral")
    umbral = f" ({medida} > {_n(u, 3)})" if u is not None else ""
    regs = [f"{x['nombre']} ({_n(x['ml'])} mL)" for x in mp.get("regiones", [])[:4]]
    vol = mp.get("vol_mm3")
    if regs or e or (vol or 0) > 0:
        texto = "conectividad" if reposo else "señal BOLD positiva"
        texto += " en " + _lista(regs) if regs else " sobre el umbral sin localización anatómica automática"
        if vol is not None and vol > 0:
            texto += f" ({_n(vol / 1000, 3)} mL en total)"
        distancia = _distancia(e)
        if distancia:
            texto += ", " + distancia
    elif vol == 0:
        texto = "ningún vóxel superó el umbral tras el recorte"
    else:
        texto = "sin cuantificación disponible"
    return f"- {mp['nombre']}{umbral} — {texto}."


def redactar(R, m, resumenes, bisturi=None):
    reposos = R.get("reposo") or []
    nombres_reposo = {rp["serie"] for rp in reposos}
    # Los resúmenes históricos de reposo carecen del campo dominio.
    def es_tarea(r):
        return r["dominio"] != "reposo" if r.get("dominio") else r["serie"] not in nombres_reposo

    tareas = [r for r in resumenes if es_tarea(r)]
    hay_reposo = bool(reposos) or len(tareas) < len(resumenes)
    les = (bisturi or {}).get("lesion")
    L = ["RM FUNCIONAL BOLD PREQUIRÚRGICA (borrador para revisión)", ""]
    ind = (m.get("indicacion") or m.get("descripcion") or "").strip()
    L.append(f"Indicación clínica — {ind or 'sin registrar'}")
    L.append(f"Mano dominante — {m.get('mano_dominante') or 'sin registrar'}")
    if les and les.get("simulada"):
        L.append("DEMOSTRACIÓN CON LESIÓN SIMULADA. Las distancias corresponden a una esfera artificial.")

    L.extend(["", "Técnica"])
    L.extend(_protocolo(r, m) for r in resumenes)
    if tareas:
        entren = sum(bool((r.get("desempeno") or {}).get("entrenado")) for r in tareas)
        L.append(f"Consta entrenamiento previo en {entren} de {len(tareas)} corridas de tarea.")
        L.append("Análisis de tarea con AFNI en el espacio del T1. Modelo lineal general por REML con ruido "
                 "ARMA(1,1). Censura por movimiento > 0.3 mm o más del 5 % de vóxeles atípicos. "
                 "Visualización de la cola positiva con umbral t por corrida derivado de p < 0.001 bilateral "
                 "por vóxel, sin corrección por comparaciones múltiples en esta capa.")
    if hay_reposo:
        L.append("Análisis de reposo con AFNI. Censura por movimiento > 0.2 mm o más del 5 % de vóxeles "
                 "atípicos, regresión de movimiento y señales de sustancia blanca y LCR, y filtro pasaaltas "
                 "de 0.01 Hz. Correlación con semillas simétricas y transformación de Fisher a z con una "
                 "estimación de los grados de libertad efectivos. Umbral z exploratorio.")
    L.append("Filtro descriptivo de extensión de 160 mm³ en la rejilla del T1."
             + (" Se conservan grupos menores que tocan la zona perilesional de 15 mm."
                if les and not les.get("simulada") else ""))
    if R.get("tractos"):
        L.append("Tractografía probabilística mediante deconvolución esférica restringida en DIPY.")

    L.extend(["", "Calidad del estudio"])
    qc = R.get("qc", [])
    limitadas = []
    for i, r in enumerate(resumenes):
        q = qc[i] if i < len(qc) else {}
        datos = []
        if q.get("mov"):
            datos.append(f"movimiento medio {q['mov']}")
        if q.get("censura") is not None:
            datos.append(f"{q['censura']} % de volúmenes censurados")
        if q.get("gl") is not None:
            datos.append(f"{q['gl']} grados de libertad de la regresión")
        if (q.get("r_mov") or 0) > 0.3:
            datos.append(f"movimiento correlacionado con la tarea (|r| máx. {_n(q['r_mov'], 2)})")
        if es_tarea(r):
            hizo = (r.get("desempeno") or {}).get("hizo_tarea")
            datos.append({"si": "hizo la tarea", "parcial": "ejecución parcial", "no": "no hizo la tarea"}
                         .get(hizo, "desempeño no registrado"))
            if (r.get("sincronia") or {}).get("detenida"):
                datos.append("corrida detenida")
                limitadas.append(r["serie"])
            elif hizo == "no":
                limitadas.append(r["serie"])
            pulsos = r.get("revision_pulsos") or {}
            if pulsos.get("estado") != "cumple":
                datos.append("sincronía por verificar (" + (pulsos.get("detalle") or "sin registro de pulsos") + ")")
                if pulsos.get("estado") == "no cumple":
                    limitadas.append(r["serie"])
        sem = q.get("semaforo") or r["resumen"].get("semaforo")
        if sem == "rojo":
            datos.append("calidad insuficiente")
            limitadas.append(r["serie"])
        if sem == "ambar":
            datos.append("calidad limitada")
        if r["resumen"].get("flip") not in (None, "NO_FLIP"):
            datos.append("revisar posible inversión izquierda-derecha")
            limitadas.append(r["serie"])
        L.append(f"- {r['serie']} — {', '.join(datos) or 'sin métricas disponibles'}.")
    for rp in reposos:
        if rp.get("volumenes_usados") is not None:
            L.append(f"- {rp['serie']} — {rp['volumenes_usados']} volúmenes útiles y {rp['gl']} grados "
                     "de libertad efectivos estimados.")
        if (rp.get("control") or {}).get("ok") is False:
            L.append(f"- {rp['serie']} — revisar la conectividad entre ambas manos y el movimiento.")
    if R.get("qc_nota"):
        L.append(R["qc_nota"])

    L.extend(["", "Hallazgos descriptivos"])
    est = {e["nombre"]: e for e in (bisturi or {}).get("estructuras", [])}
    if les:
        donde = _lista([x["nombre"] for x in R.get("lesion_regiones", [])[:2]])
        tipo = "Lesión simulada" if les.get("simulada") else "Máscara de lesión"
        volumen = _n(les["vol_ml"]) if les["vol_ml"] >= 0.1 else "< 0.1"
        L.append(f"- {tipo} de {volumen} mL" + (f", con superposición a {donde}" if donde else "") + ".")
        if not est:
            L.append("- Sin estructuras medibles. No se pudo estimar la distancia a la lesión.")
    for mp in R.get("mapas", []):
        L.append(_hallazgo(mp, est.get(mp["nombre"])))
    if R.get("mapas"):
        L.append("")

    lat = R.get("lateralidad")
    if lat:
        g, ro = lat["global"], lat["rois"]
        fuente = lat.get("mapa") or R.get("titulo_lenguaje") or "primer mapa de lenguaje"
        L.append(f"Lateralidad de la señal de lenguaje estimada en un mapa ({fuente}). "
                 "Índice de lateralidad (LI) por bootstrap ponderado entre umbrales. Los valores "
                 "positivos favorecen el lado izquierdo.")
        filas = [("Global", g), ("Frontal", ro["frontal"]), ("Temporoparietal", ro["temporoparietal"])]
        filas.extend((f"Vía {k}", v) for k, v in (lat.get("vias") or {}).items())
        for nombre, fila in filas:
            valor = _li(fila.get("li_bootstrap"))
            if fila.get("lado") in ("no evaluable", "sin activación suficiente") or valor == "no evaluable":
                L.append(f"- {nombre} — no evaluable.")
                continue
            L.append(f"- {nombre} — LI {valor}, patrón {fila['lado']}.")
            if fila.get("aviso"):
                L.append(f"  Revisar la discrepancia con el conteo al umbral ({fila['aviso']}).")
        if g.get("li_magnitud") is not None:
            L.append(f"LI global por magnitud positiva en la máscara analizada {_li(g['li_magnitud'])}.")
        L.append("")

    rb = R.get("robustez")
    if rb and rb.get("mapas"):
        L.append("Sensibilidad a las variantes del análisis")
        L.append("Variantes incluidas — " + _lista(rb.get("variantes", [])) + ".")
        for n, v in rb["mapas"].items():
            p = (f"{_n(v['estable_pct'], 0)} % de los vóxeles positivos del mapa de referencia aparece "
                 "en al menos 5 de 6 variantes" if v.get("estable_pct") is not None
                 else "sin vóxeles sobre el umbral en la rejilla de referencia de AFNI")
            if v.get("li_rango"):
                p += f", LI por conteo entre {_li(v['li_rango'][0])} y {_li(v['li_rango'][1])}"
            L.append(f"- {n} — {p}.")
        L.append("La estabilidad entre variantes de los mismos datos no mide la reproducibilidad entre sesiones.")
        L.append("")

    haces = [e for e in est.values() if e.get("tipo") == "haz"]
    if haces:
        L.append("Haces reconstruidos")
        for e in haces:
            L.append(f"- {e['nombre']} {_distancia(e)}".rstrip() + ".")
        L.append("")

    z = R.get("zonas")
    if z and z.get("regiones"):
        L.append("Zonas con señal limitada")
        for n, v in z["regiones"].items():
            causas = v.get("por_causa") or {}
            causa = f" (predomina {max(causas, key=causas.get)})" if causas else ""
            L.append(f"- {n} — {_n(v['ciega_pct'])} % del volumen marcado{causa}.")
        L.append("")

    L.append("Limitaciones")
    sin_tiempo = [r["serie"] for r in resumenes if (r["resumen"].get("slice_timing") or {}).get("corregido") is False]
    if sin_tiempo:
        L.append(f"Sin corrección del tiempo de adquisición de los cortes en {_lista(sin_tiempo)}.")
    sin_dist = [r["serie"] for r in resumenes if not (r["resumen"].get("distorsion") or {}).get("corregida")]
    if sin_dist:
        L.append(f"No consta corrección de la distorsión del EPI en {_lista(sin_dist)}. Revisar el registro local.")
    if any(not (r.get("desempeno") or {}).get("hizo_tarea") for r in tareas):
        L.append("El registro del desempeño de las tareas está incompleto.")
    if (R.get("bisturi") or {}).get("borrador"):
        L.append("La máscara automática del FLAIR requiere revisión del contorno.")
    if les and est:
        L.append("Las distancias entre centros de vóxeles dependen del registro, la distorsión, el suavizado "
                 "y el umbral. Miden proximidad entre máscaras y no establecen márgenes quirúrgicos seguros.")
    if hay_reposo:
        L.append("La conectividad en reposo es exploratoria. Por sí sola no establece dominancia ni función indispensable.")
    if lat:
        L.append("La lateralización de un mapa de tarea no sustituye el Wada ni el mapeo cortical directo.")
    if R.get("motor"):
        L.append("El lado del pico se estima por el signo de x en el escáner. Verificar la línea media anatómica "
                 "en el T1, especialmente si la cabeza está rotada o descentrada.")
    L.append("La ausencia de señal detectable no excluye función. La alteración del acoplamiento "
             "neurovascular puede producir falsos negativos.")

    imp = []
    if limitadas:
        imp.append("Revisar antes de interpretar las corridas con limitaciones importantes "
                   f"({_lista(list(dict.fromkeys(limitadas)))}). Se omite la síntesis automática.")
    else:
        if lat:
            li = _li(g.get("li_bootstrap"))
            if li == "no evaluable" or g["lado"] in ("no evaluable", "sin activación suficiente"):
                imp.append("Lateralidad de la señal de lenguaje no evaluable.")
            elif g.get("aviso"):
                imp.append("Discrepancia entre los índices de lateralidad. Revisar los mapas.")
            else:
                imp.append(f"Patrón de señal de lenguaje {g['lado']} en el mapa analizado (LI {li}).")
        for mp in R.get("motor", []):
            if mp.get("t") is not None and mp["t"] > 0 and (mp.get("vol_mm3", 1) or 0) > 0:
                lado = mp.get("hemisferio")
                estimado = f", lado estimado {lado}" if lado in ("izquierdo", "derecho") else ""
                imp.append(f"Pico de {mp['nombre']} (t {_n(mp['t'], 1)}{estimado}).")
        if les and est:
            medida = min((e for e in est.values() if e.get("dist_mm") is not None),
                         key=lambda e: e["dist_mm"], default=None)
            if medida:
                imp.append(f"Estructura medida más próxima — {medida['nombre']} {_distancia(medida)}.")
    if not imp:
        imp.append("La interpretación de los mapas queda pendiente de revisión especializada.")
    L.extend(["", "Impresión"])
    L.extend(f"{i}. {x}" for i, x in enumerate(imp, 1))
    L.extend(["", "Borrador generado por Elocuente. Requiere revisión y firma del neurorradiólogo."])
    return "\n".join(L)
