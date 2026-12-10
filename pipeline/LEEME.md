# Elocuente · servidor de análisis

La consola de paradigmas ya no se queda en «descargar archivos»: al terminar una corrida aparece **Analizar en el servidor**. La página `app/analisis.html` sube las series al servidor de análisis, muestra cada etapa conforme avanza y abre el reporte ahí mismo.

## Arrancar

```bash
python3 ~/proyectos/paradigmas_fmri/pipeline/servidor_analisis.py
```

- Escucha en el puerto **8790**. La primera vez crea `~/.config/suite_fmri/config.json` con una **clave** al azar y la imprime. Esa clave va en la página de análisis, una sola vez por navegador.
- Desde la laptop del cuarto de control: dirección `http://servidor:8790` (o la IP de Tailscale). La consola sigue abriéndose en la laptop con `servir.py`, porque la proyección al monitor del paciente necesita `localhost`.
- En la propia servidor también sirve la consola: `http://localhost:8790/app/index.html`.
- **Desde la Mac o la laptop, todo completo (recomendado):** `https://<máquina>.<tailnet>.ts.net:8791/app/index.html`. Es HTTPS sólo dentro de Tailscale (`tailscale serve --bg --https=8791 http://127.0.0.1:8790`; se quita con `tailscale serve --https=8791 off`). Al ser HTTPS, la consola puede elegir monitores y poner al paciente en pantalla completa sin copiar `app/` a la laptop, y la página de análisis usa esa misma dirección sola. La clave se pone una vez por navegador. Si la máquina cambia de nombre en Tailscale, rehacer los `serve` con `un nuevo `tailscale serve``.
- Sólo para la red de Tailscale; no exponer a internet.

## Qué hace con un caso

`suite.py` corre las etapas y escribe `estado.json` después de cada cambio:

1. Recibir y convertir: DICOM, zip o NIfTI → NIfTI (dcm2niix con anonimización BIDS).
2. Control de calidad del BOLD: el reposo sin fluctuaciones fisiológicas se bloquea (`qc_bold.py`).
3. fMRI por corrida: `fmri_tareas.py` (AFNI, REML, suavizado 4 mm) con el `events.tsv` que generó la consola.
4. Parénquima: FSL FAST; los mapas se recortan a sustancia gris y blanca.
5. Lateralidad: FNIRT al MNI, Harvard-Oxford, LI ponderado con bootstrap.
6. Tractos (si hay difusión): DIPY CSD, CST y arqueado.
7. Bisturí virtual (`p6_bisturi.py`): con máscara de lesión (NIfTI dibujado sobre el T1 del estudio, campo «Lesión» en la página de análisis o `"lesion"` en `caso.json`), distancia borde a borde y volumen dentro de la lesión para cada activación y haz; riesgo alto < 5 mm, intermedio 5–10, bajo > 10. Siempre deja nubes de superficie (2 mm) para que el visor mida en vivo desde la cruz. El demo usa `"lesion": "simulada"` (esfera de 9 mm junto a la mano y el CST, marcada como simulada).
8. DICOM: fusión color para PACS (con el contorno rojo de la lesión) y serie de 12 bit para navegación.
9. Reporte: visor NiiVue, bloque «Bisturí virtual» (tabla con semáforo, margen de resección, punta en vivo), distancias pico-haz, control de calidad.

**Caché:** el GLM, la segmentación con el registro y la tractografía se guardan en `~/casos/suite_cache` por huella de la entrada. Si la misma serie vuelve a llegar se reutiliza y la etapa lo marca «misma entrada». El caso de demostración (ds000114) queda sembrado con `python suite.py --sembrar-demo` y corre en unos 15 s.

**Contrastes:** si la corrida tiene una tarea y un control activo (p. ej. palabras contra símbolo) se usa tarea − control; si no, cada condición contra el reposo.

## PACS

Para «Enviar al PACS», agregar al config:

```json
"pacs": {"host": "10.0.0.5", "puerto": 104, "aet": "SUITEFMRI", "aec": "PACS"}
```

Usa `storescu` (dcmtk). No se ha probado contra el PACS del hospital.

## Línea de comandos

- Demo completa sin consola: `bash suite_demo.sh`.
- Un caso armado a mano: `~/venvs/dipy/bin/python suite.py CARPETA` (con `caso.json`; formato en el encabezado de `suite.py`).
