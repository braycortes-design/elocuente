# Elocuente · demo de 5 minutos para el jurado

Material abierto antes de empezar: el servidor de análisis corriendo en el servidor de análisis (`pipeline/servidor_analisis.py`), la consola y el copiloto (`app/` vía `servir.py`), la página «Análisis» ya conectada con su clave, la caja de sincronía conectada por USB y una carpeta con las series DICOM 9100 y 9101 cargadas en Horos u OsiriX. Respaldo si falla la red: el enlace del artifact del reporte.

## 0:00–0:40 · El problema
- Las Philips del hospital (Ambition X 1.5 T e Ingenia 3 T) solo traen IViewBOLD y FiberTrak con tensor.
- El software comercial de planeación prequirúrgica cuesta licencia anual y no se puede auditar.
- La propuesta: la misma cadena con herramientas abiertas, corriendo en una computadora del hospital, sin que los datos salgan.

## 0:40–1:40 · Antes del estudio: copiloto y sincronía
- En el copiloto, capturar el caso: lesión frontal izquierda, diestro, Ingenia 3T.
- Propone lenguaje (ASFNR) y motor de mano, con la **potencia estimada** de cada paradigma. Está calibrada con el ruido medido en el Ingenia (tSNR 125).
- Prueba de sincronía en vivo: pulsar la caja (o la tecla `s`) y mostrar los pulsos llegando cada TR, con la desviación en ms.
- Dato de la IFU p. 950: la caja FBI da TTL de 4 V y 5 µs. Se configura en la página din/angio con «dispositivo ext. sincr.» = Sí.

## 1:40–3:30 · Después del estudio: del clic al reporte
- Al terminar la corrida, la consola ofrece «Analizar en el servidor». En la página de análisis pulsar «Caso de demostración».
- Las nueve etapas se encienden una tras otra: conversión, control de calidad, GLM por corrida, parénquima, lateralidad, tractos, DICOM y reporte. Tarda unos 15 s porque lo pesado ya se calculó para estas mismas series, y cada etapa lo dice («misma entrada»). Un caso nuevo corre AFNI, FSL y DIPY completos.
- El reporte se abre ahí mismo, en la misma página. Caso público ds000114: es un voluntario sano, así que se puede mostrar sin problemas de privacidad.
- **Lenguaje:** LI global +0.62, dominancia izquierda. Señalar que bootstrap y conteo coinciden y que la curva sube con el umbral. Frontal +0.29, temporoparietal +0.61.
- **Motor:** dedos, pie y labios en el hemisferio izquierdo, con su somatotopía.
- **Tractos:** arqueado izquierdo con 1,027 fibras y derecho con 122; la asimetría es la esperada en un diestro. Mostrar también el CST.
- **La cifra quirúrgica:** el pico de lenguaje queda a 3.3 mm del arqueado izquierdo y el de mano a 5.0 mm del CST. Con lesión se mide lesión→haz y lesión→activación.
- Mover el umbral t en vivo y cambiar a la vista 3D.
- Suavizado de 4 mm y mapas recortados al parénquima (FSL FAST): se quitaron 107 mL de señal fuera del tejido (venas piales y LCR de los surcos). El LI es estable: +0.57 a 6 mm y +0.62 a 4 mm.

## 3:30–4:20 · Seguridad: el control de calidad
- Fila «Reposo Ingenia 3T: Bloqueada». Es una serie real del hospital (anonimizada) que no tiene fluctuaciones BOLD: autocorrelación −0.01 frente a 0.2–0.4.
- El sistema la detecta en segundos y no deja dibujar un mapa con ella. Ese error no lo detiene ningún software comercial.
- La misma tractografía corre en la DKI multicapa del Ingenia: CST de 1,644 y 1,105 fibras, arqueado de 553 y 146.

## 4:20–5:00 · Al PACS y al quirófano
- Abrir en Horos la serie 9100 (fusión color, convención radiológica) y la 9101 (gris de 12 bit con fMRI y tractos grabados, importable a neuronavegación).
- Cierre: de la última dinámica al reporte y al PACS sin salir de la consola (o con un comando, `pipeline/suite_demo.sh`). Siguientes pasos: validar en fantoma, medir el pulso con osciloscopio y comparar contra Wada o mapeo cortical directo.

## Si preguntan
- **¿Es diagnóstico?** No todavía. Cada imagen lo dice. Falta la validación local y la aprobación del comité.
- **¿Por qué no se usó un paciente del hospital?** El único reposo Philips disponible no tenía señal, y el control de calidad lo bloqueó. Eso también es parte de la demo.
- **Difusión:** sin corrección de corrientes de Foucault ni distorsión todavía (FSL eddy/topup es el siguiente paso).
