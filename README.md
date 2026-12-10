# Elocuente · by RadCortex

Planeación prequirúrgica abierta con fMRI y tractografía para resonadores Philips (Ambition X 1.5 T e
Ingenia 3 T). Cubre todo el estudio:

1. Antes del estudio, el **copiloto** arma el protocolo para el caso clínico.
2. Durante el estudio, la **consola** proyecta los paradigmas al paciente, sincronizada con el resonador
   por la **caja de trigger**.
3. Después del estudio, el **servidor de análisis** convierte las series, corre el GLM, segmenta, mide la
   lateralidad, reconstruye los tractos y calcula el **bisturí virtual** (margen lesión ↔ elocuente).
   Entrega un **reporte navegable** y series **DICOM** para PACS y neuronavegación.

> **Estado: demostración, no diagnóstico.** Ninguna salida está validada para uso clínico. Cada imagen
> DICOM lleva la leyenda «NO DIAGNÓSTICO - DEMOSTRACIÓN».

---

## Contenido

- [Cómo encaja todo](#cómo-encaja-todo)
- [Estructura del repositorio](#estructura-del-repositorio)
- [Instalación (servidor de análisis)](#instalación-servidor-de-análisis)
- [Arranque](#arranque)
- [Un caso de principio a fin](#un-caso-de-principio-a-fin)
- [El pipeline etapa por etapa](#el-pipeline-etapa-por-etapa)
- [Cómo se hace el mapa de activación](#cómo-se-hace-el-mapa-de-activación)
- [Bisturí virtual](#bisturí-virtual)
- [Reposo (resting state)](#reposo-resting-state)
- [Formato de `caso.json`](#formato-de-casojson)
- [API del servidor](#api-del-servidor)
- [Salidas de un caso](#salidas-de-un-caso)
- [Caché](#caché)
- [Caso de demostración](#caso-de-demostración)
- [Límites conocidos](#límites-conocidos)
- [Referencias](#referencias)

---

## Cómo encaja todo

```mermaid
flowchart LR
  subgraph Cuarto de control
    CO[Copiloto<br>app/copiloto.html] -->|protocolo y paradigmas| CON[Consola<br>app/index.html]
    CON -->|ventana del paciente| PAC[Proyector / pantalla en el bore<br>app/paciente.html]
    TRG[Caja de trigger<br>caja_trigger/] -->|pulso por TR| CON
  end
  MR[Resonador Philips] -->|TTL 4 V por dinámica| TRG
  MR -->|series DICOM| AN[Página de análisis<br>app/analisis.html]
  CON -->|corridas con events.tsv| AN
  AN -->|sube por Tailscale, clave X-Clave| SRV[Servidor de análisis<br>pipeline/servidor_analisis.py]
  SRV --> SUITE[suite.py<br>9 etapas]
  SUITE --> REP[Reporte navegable<br>NiiVue]
  SUITE --> DCM[DICOM color + navegación]
  DCM -->|storescu| PACS[(PACS / navegador)]
```

- La **consola** corre en la laptop del cuarto de control, sin internet. Proyecta al paciente en un
  monitor extendido (Window Management API en Chrome o Edge; modo manual en Safari y Firefox), registra
  cada pulso del resonador y guarda la corrida con su `events.tsv`.
- El **servidor** corre en la computadora de análisis (una NVIDIA servidor Linux, ARM). Sólo es accesible
  dentro de la red Tailscale y pide una clave en cada llamada a la API.

## Estructura del repositorio

| Carpeta | Qué hay |
|---|---|
| `app/` | Interfaz web. `index.html` consola de paradigmas · `paciente.html` lo que ve el paciente · `copiloto.html` del caso clínico al protocolo · `analisis.html` subir series y seguir el análisis · `servir.py` servidor local en :8765 · `LEEME.txt` manual de la consola. |
| `pipeline/` | Análisis. `servidor_analisis.py` (HTTP en :8790) · `suite.py` orquestador · `qc_bold.py`, `enmascarar.py`, `p1`…`p6` etapas · `suite_demo.sh` demo por línea de comandos · `LEEME.md`. |
| `tareas/` | GLM de tareas con AFNI (`fmri_tareas.py`), figuras, visor y reporte de nilearn. Lo llama `suite.py`. |
| `caja_trigger/` | Caja de sincronía: Raspberry Pi Pico + optoacoplador H11L1 que convierte el TTL del resonador en tecla/serie USB. Esquema y firmware. |
| `marca/` | Logo (generado por `generar_marca.py`), animaciones del splash. |
| `demo/` | `GUION_DEMO.md` (guion de 5 min para el jurado) y la plantilla del reporte (`demo/reporte/index.html` + NiiVue). |
| `pruebas/` | Pruebas de interfaz con Playwright. |

No se versionan datos: NIfTI, DICOM, tractos, `~/casos`, la configuración con la clave ni el material
de entrega (ver `.gitignore`).

## Instalación (servidor de análisis)

Probado en Ubuntu ARM64 (servidor Linux). Las rutas a herramientas están al inicio de `pipeline/suite.py`:

| Variable en `suite.py` | Por defecto | Para qué |
|---|---|---|
| `AFNI` | `~/abin` | `afni_proc.py`, `3dDeconvolve`/`3dREMLfit`, `3dAFNItoNIFTI` |
| `FSL` | `~/fsl` | `bet`, `fast`, `flirt`, `fnirt` |
| `PYA` | `~/miniconda/envs/hippunfold24/bin/python` | Python con AFNI en el PATH y nilearn (GLM de tareas) |
| `PYD` | `~/venvs/dipy/bin/python` | DIPY, nibabel, scipy (parénquima, lateralidad, tractos, bisturí, reporte) |
| `PYH` | `~/venvs/hdlab/bin/python` | pydicom y Pillow (series DICOM) |

Además: `dcm2niix` en el PATH (conversión), `storescu` de dcmtk (envío a PACS, opcional) y Tailscale
(acceso remoto y HTTPS).

Variables de entorno opcionales: `SUITE_CACHE` (por defecto `~/casos/suite_cache`), `SUITE_HILOS` (16).

## Arranque

```bash
# Servidor de análisis (crea ~/.config/suite_fmri/config.json con una clave nueva la primera vez)
cd pipeline && python3 servidor_analisis.py            # http://<máquina>:8790/app/index.html

# HTTPS sólo dentro de la tailnet (la consola necesita contexto seguro para elegir monitores)
tailscale serve --bg --https=8791 http://127.0.0.1:8790 # https://<máquina>.<tailnet>.ts.net:8791/app/
```

La consola también funciona sola en la laptop: `python app/servir.py` → `http://localhost:8765`.
La clave está en `~/.config/suite_fmri/config.json` (permisos 600) y se escribe una vez por navegador
en la página de análisis. Para enviar al PACS se agrega
`"pacs": {"host": "…", "puerto": 104, "aet": "SUITEFMRI", "aec": "PACS"}` a ese archivo.

## Un caso de principio a fin

1. **Copiloto:** se captura el caso (lesión, lateralidad manual, equipo). Propone paradigmas según la
   ASFNR, estima la potencia de cada uno con un GLM simulado sobre ruido medido en el Ingenia y
   genera la hoja del técnico.
2. **Sincronía:** en el Philips, página din/angio: «dispositivo ext. sincr.» = Sí, «inicio en din.» = 1,
   «intervalo (din.)» = 1 (IFU Ingenia Ambition R12.1, p. 950). La caja convierte cada pulso en una tecla.
3. **Consola:** se elige monitor del paciente, se ajusta el recuadro a la pantalla del bore (tamaño,
   posición, volteo, cuadrícula de alineación) y se corre el paradigma. Al terminar, la corrida queda
   guardada con su `events.tsv` y los tiempos reales de cada pulso.
4. **Análisis:** «Analizar en el servidor» abre `analisis.html`. Se suben el BOLD de cada corrida, el
   T1 3D, la difusión (opcional) y la máscara de la lesión (opcional). La página muestra cada etapa en
   vivo y al final abre el reporte.
5. **Entrega:** el reporte se revisa en el navegador. Las series DICOM se descargan en zip o se envían
   al PACS.

## El pipeline etapa por etapa

`pipeline/suite.py CASO` lee `CASO/caso.json`, corre las etapas en orden y escribe `CASO/estado.json`
después de cada cambio (lo que la página de análisis consulta). Cada etapa termina en `listo`, `aviso`,
`omitida`, `bloqueada` o `error`, con un detalle legible.

| # | Etapa | Herramienta | Qué hace |
|---|---|---|---|
| 1 | Recibir y convertir | `dcm2niix -ba y` | DICOM, zip o NIfTI → NIfTI anonimizado con su JSON BIDS. Avisa si el TR del DICOM no coincide con el de la consola. |
| 2 | Control de calidad | `qc_bold.py` | Sobre el BOLD crudo: tSNR, autocorrelación a 1 TR, correlación entre voxeles vecinos, potencia 0.01–0.1 Hz. Un **reposo** sin fluctuaciones fisiológicas (lag-1 < 0.10 o vecinos < 0.10) se **bloquea**. |
| 3 | fMRI por corrida | `tareas/fmri_tareas.py` (AFNI) | GLM en el espacio del T1 del paciente. Ver [Cómo se hace el mapa](#cómo-se-hace-el-mapa-de-activación). |
| 4 | Parénquima | FSL `bet` + `fast` | Sustancia gris + blanca (PVE > 0.5, apertura, componente mayor). Todo mapa se recorta ahí. |
| 5 | Lateralidad | FSL `flirt` + `fnirt`, `p2_lateralidad.py` | T1 → MNI152; ROIs de Harvard-Oxford (frontal: IFG opercular y triangular; temporoparietal: STG/MTG posteriores, supramarginal, angular) llevadas al paciente. LI ponderado por umbral con bootstrap y LI por conteo. |
| 6 | Tractos | DIPY, `p3_tractos.py` | Tensor → FA → FMRIB58 (FNIRT) para traer el atlas JHU; CSD con respuesta automática; seguimiento probabilístico sembrado en el atlas; filtro por territorio y extremos; registro rígido b0 → T1. CST y arqueado, ambos lados. |
| 7 | Bisturí virtual | `p6_bisturi.py` | Margen lesión ↔ cada activación y haz, y nubes de superficie para medir en vivo. Ver [Bisturí virtual](#bisturí-virtual). |
| 8 | DICOM | `p4_dicom.py` | Dos series con el FrameOfReference del T1: **color** (Secondary Capture RGB: T1 gris, mapas en escala caliente, tractos en color, contorno rojo de la lesión) para PACS, y **navegación** (MR 12 bit, monocromo, activación y tractos grabados a intensidad máxima) para Brainlab/StealthStation. |
| 9 | Reporte | `p5_reporte.py` | `reporte/index.html` + `datos/`: visor NiiVue (3 planos + 3D, capas, umbral en vivo), bisturí virtual, lateralidad con curva LI–umbral, motor, tractos, distancia pico→haz, control de calidad, series exportadas, método y límites. |

Las etapas que no aplican se omiten con su motivo (sin lenguaje no hay lateralidad, sin difusión no
hay tractos).

## Cómo se hace el mapa de activación

Es la etapa 3 más el recorte de la 4. Para cada corrida de tarea:

1. **Entrada.** BOLD 4D, `events.tsv` de la consola (inicio y duración de cada bloque, con los tiempos
   reales de los pulsos) y T1 3D. Se arma un BIDS mínimo dentro del caso.
2. **Preprocesamiento (`afni_proc.py`)**, bloques `tshift align volreg blur mask scale regress`:
   - `tshift`: corrección de tiempo de corte si el DICOM trae `SliceTiming`.
   - `align`: EPI → T1 del paciente con costo `lpc+ZZ`, `-giant_move` y `-check_flip` (detecta volteos
     izquierda-derecha entre EPI y T1).
   - `volreg`: corrección de movimiento al volumen con menos *outliers*, concatenada con el registro al T1
     en una sola interpolación (rejilla de 2 mm); calcula el tSNR.
   - `blur`: suavizado gaussiano de **4 mm** FWHM.
   - `mask` y `scale`: máscara EPI∩T1 y escala a % de cambio de señal.
3. **Modelo (`regress`).** Cada condición como bloque (`BLOCK(duración,1)`, o `dmBLOCK` si las duraciones
   varían) convolucionado con la respuesta hemodinámica; 6 parámetros de movimiento por corrida como
   regresores; **censura** de volúmenes con movimiento > 0.3 mm o > 5 % de voxeles atípicos;
   estimación **REML con ruido ARMA(1,1)** (`3dREMLfit`).
4. **Contraste.** Si la corrida tiene una tarea y un control activo (p. ej. palabras − símbolos) el mapa es
   tarea − control. Si no, cada condición contra el reposo (el mapa motor clínico habitual; también da la
   somatotopía dedos / pie / labios).
5. **Umbral.** t crítico para **p < 0.001 bilateral** con los grados de libertad del modelo (≈ 3.35 en la
   demo) y **clúster mínimo de 160 mm³**.
6. **Recorte al parénquima.** El mapa t se multiplica por la máscara de sustancia gris + blanca de FAST.
   Lo que queda fuera (venas piales, LCR de los surcos) se quita y se informa cuánto fue (en la demo,
   107 mL sobre el umbral).
7. **Lo que se reporta.** Pico (t máx, hemisferio), volumen sobre el umbral, LI del lenguaje y la
   distancia del pico al haz que le corresponde (lenguaje → arqueado del hemisferio dominante; mano y pie
   → CST del lado del pico; la cara va por la vía corticobulbar, que no se reconstruye).

En el visor, el umbral se puede mover en vivo; las escalas de color arrancan en un tono claro con alfa 0
debajo del umbral para que el borde no se confunda con fondo.

## Bisturí virtual

`pipeline/p6_bisturi.py`, entre tractos y DICOM.

- **Estructuras elocuentes:** cada mapa fMRI sobre el umbral dentro del parénquima y cada haz
  reconstruido (todo voxel con al menos una fibra: criterio conservador).
- **Con lesión** (máscara NIfTI dibujada sobre el T1 de ese estudio en ITK-SNAP o 3D Slicer, que se sube
  en el campo «Lesión» de la página de análisis): para cada estructura, la distancia mínima borde a borde
  (transformada de distancia euclidiana en mm, respetando el tamaño de voxel), el volumen que queda dentro
  de la lesión y el par de puntos más cercanos. La lesión se lleva a la rejilla del T1 de AFNI por
  coordenadas de mundo, así que debe estar en el mismo espacio del escáner que el T1 subido.
- **Riesgo:** alto < 5 mm, intermedio 5–10 mm, bajo > 10 mm.
- **En vivo:** la superficie de cada estructura se submuestrea a 2 mm y viaja al visor como int16 en
  base64. La cruz del visor hace de punta del bisturí y mide la distancia a cada estructura (error de
  alrededor de 1 mm); dice «dentro» si el voxel cae en la lesión o sobre el umbral del mapa.
- **En el reporte:** tabla con semáforo (clic en una fila → salta al punto más cercano), margen de
  resección de 0 a 20 mm que dice qué se alcanza, y la lista en vivo de la punta.
- **En el DICOM:** contorno axial rojo de la lesión sólo en la serie de color (en la de navegación todo se
  graba a la misma intensidad y se confundiría con la activación).
- **Demo:** con `"lesion": "simulada"` se fabrica una esfera de 9 mm junto a la mano y el CST, marcada como
  simulada en todas partes.

## Reposo (resting state)

Estado actual:

- **En la suite**, una corrida con `"dominio": "reposo"` pasa sólo por el control de calidad de la
  etapa 2: si no tiene fluctuaciones fisiológicas se bloquea con la cifra que lo demuestra; si es apta,
  queda como «sólo control de calidad en esta versión».
- **Fuera de la suite**, `pipeline/p1_reposo_mapas.py` saca mapas de conectividad por semillas (perilla
  motora, IFG y STG posterior, ambos lados, esfera de 6 mm en MNI) y el LI del lenguaje con bootstrap,
  excluyendo 10 mm alrededor de cada semilla. Espera un reposo ya procesado por `afni_proc` en MNI
  (pasabanda 0.01–0.1 Hz) y no está conectado al servidor.

El reposo complementa la tarea, no la sustituye.

## Formato de `caso.json`

```json
{
  "id": "…", "etiqueta": "VOL01", "blur": 4,
  "t1": "entradas/t1",
  "corridas": [
    {"nombre": "Lenguaje · palabras", "dominio": "lenguaje|motor|visual|reposo", "paradigma": "verbos",
     "bold": "entradas/bold0", "events": "entradas/bold0_events.tsv",
     "sidecar": "opcional .json BIDS", "tr": 2.0, "nombres": {"Task": "Verbos"}}
  ],
  "dwi": "entradas/dwi"  |  {"dwi": "…nii.gz", "bval": "…", "bvec": "…"}  |  null,
  "lesion": "entradas/lesion"  |  "simulada",
  "qc_extra": [{"serie": "…", "qc": "ruta a un json de qc_bold"}],
  "paciente": "ANON^VOL01", "descripcion": "texto", "limites": "texto"
}
```

Las rutas son relativas al caso o absolutas; cada entrada puede ser carpeta DICOM, zip o NIfTI.
Lo arma el servidor a partir de lo que sube la página de análisis.

## API del servidor

Todo bajo `/api` pide la cabecera `X-Clave`.

| Método y ruta | Qué hace |
|---|---|
| `GET /app/…` | La interfaz (`app/`). `/` redirige a la consola. |
| `GET /nombre` | Nombre MagicDNS de la máquina (público; lo usa el hub para armar la liga HTTPS). |
| `GET /api/salud` | Estado del servidor, si hay demo, PACS configurado, cola. |
| `POST /api/demo` | Crea y encola el caso de demostración. |
| `POST /api/casos` | Crea un caso con sus corridas (JSON); devuelve el `id`. |
| `PUT /api/casos/<id>/archivos/<rol>/<archivo>` | Sube un archivo; rol `t1`, `dwi`, `lesion` o `bold<n>`. |
| `POST /api/casos/<id>/analizar` | Revisa que esté todo y encola el análisis. |
| `GET /api/casos/<id>/estado` | `estado.json` con cada etapa. |
| `GET /api/casos/<id>/dicom.zip` | Las series DICOM en zip. |
| `POST /api/casos/<id>/pacs` | Envía las series al PACS configurado (`storescu`). |
| `GET /casos/<id>/reporte/…` | El reporte del caso. |

## Salidas de un caso

```
~/casos/suite/<id>/
  caso.json  estado.json  suite.log  logs/<etapa>.log
  entradas/            lo que se subió
  nifti/  bids/        conversiones
  anat.nii.gz          T1 en el marco de AFNI (referencia de todo lo demás)
  mapas/t_<cond>.nii.gz  y  t_<cond>_par.nii.gz (recortado al parénquima)
  lateralidad/lateralidad.json
  tractos/ → caché     <haz>.tck, densidad_<haz>.nii.gz, metricas.json
  bisturi/             bisturi.json, lesion.nii.gz
  dicom/9100_color/  dicom/9101_navegacion/
  reporte/index.html + datos/ (resumen.json, bisturi.json, volúmenes y fibras en base64)
```

## Caché

Lo caro se guarda en `SUITE_CACHE` con una huella de la entrada: el GLM (BOLD + events + suavizado +
nombres + metadatos), la segmentación y el registro al MNI (huella del T1) y la tractografía (difusión +
T1). Si la misma serie vuelve a llegar se reutiliza y la etapa lo dice («misma entrada»). El caso de
demostración corre en unos 20 s con la caché sembrada.

## Caso de demostración

Datos públicos de un voluntario sano: OpenNeuro **ds000114**, sujeto 07 (CC0), 1.5 T. Lenguaje
(generación encubierta de verbos), motor (dedos, pie, labios) y difusión.

```bash
bash pipeline/suite_demo.sh                       # CASO=~/casos/suite/demo_cli por defecto
python3 -m http.server -d ~/casos/suite/demo_cli/reporte 8770
```

O desde la página de análisis, botón «Caso de demostración». La ruta al dataset está en
`DEMO_BIDS` (`suite.py`); `python pipeline/suite.py --sembrar-demo` deja en caché una corrida previa.

## Límites conocidos

- Sin validación local: falta escanear sujetos en el Ambition X y el Ingenia con la caja de trigger y
  comparar contra la referencia (FSL FEAT, IViewBOLD de Philips, mapeo cortical directo).
- Difusión sin corrección de corrientes de Foucault ni de distorsión por susceptibilidad.
- El LI de una sola tarea no sustituye el Wada ni el mapeo cortical directo; la ausencia de fibras no
  prueba la ausencia del haz.
- La vía corticobulbar (cara, boca) no se reconstruye.
- El reposo sólo tiene control de calidad dentro de la suite.
- Envío a PACS no probado contra el PACS del hospital; importación en navegador no probada.

## Referencias

- Cox RW. AFNI: software for analysis and visualization of functional magnetic resonance neuroimages. *Comput Biomed Res* 1996.
- Jenkinson M, et al. FSL. *NeuroImage* 2012.
- Garyfallidis E, et al. DIPY, a library for the analysis of diffusion MRI data. *Front Neuroinform* 2014.
- Tournier JD, et al. Robust determination of the fibre orientation distribution in diffusion MRI: non-negativity constrained super-resolved spherical deconvolution. *NeuroImage* 2007.
- Wilke M, Lidzba K. LI-tool: a new toolbox to assess lateralization in functional MR-data. *J Neurosci Methods* 2007.
- Black DF, et al. American Society of Functional Neuroradiology–recommended fMRI paradigm algorithms for presurgical language assessment. *AJNR* 2017.
- Gorgolewski KJ, et al. A test-retest fMRI dataset for motor, language and spatial attention functions. *GigaScience* 2013 (OpenNeuro ds000114).
- Rorden C, et al. NiiVue: visor web de neuroimagen (github.com/niivue/niivue).

---

Elocuente · by RadCortex. Repositorio privado; licencia por definir.
