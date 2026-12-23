# Referencia técnica

La descripción general y la instalación están en el [README](../README.md).

## Dependencias

`pipeline/suite.py` busca cada herramienta en una ruta por defecto, y cada ruta se cambia con su variable de entorno.

| Variable | Por defecto | Para qué |
|---|---|---|
| `SUITE_AFNI` | `~/abin` | `afni_proc.py`, `3dREMLfit`, `3dTproject`, `3dAFNItoNIFTI` |
| `SUITE_DSI` | `~/herramientas/dsistudio` | DSI Studio para la segunda opinión de los tractos (opcional) |
| `SUITE_DSI_IMAGEN` | `dsistudio-spark:local` | Imagen de Docker en que corre DSI Studio |
| `SUITE_FSL` | `~/fsl` | `fast`, `flirt`, `fnirt`, `applywarp`, `feat` |
| `SUITE_PYA` | `~/miniconda/envs/hippunfold24/bin/python` | Python con nilearn y AFNI en el PATH (tarea y preprocesamiento del reposo) |
| `SUITE_PYD` | `~/venvs/dipy/bin/python` | DIPY, nibabel y scipy (parénquima, lateralidad, mapas de reposo, tractos, bisturí, reporte) |
| `SUITE_PYH` | `~/venvs/hdlab/bin/python` | pydicom y Pillow (series DICOM) |
| `SUITE_CACHE` | `~/casos/suite_cache` | Caché de los pasos lentos (GLM, segmentación, registro, tractos) |
| `SUITE_HILOS` | `16` | Hilos para AFNI, FSL y DIPY |
| `ELOCUENTE_OLLAMA` | `http://127.0.0.1:11434` | Dirección de Ollama, para Elo |
| `ELOCUENTE_MODELO` | `qwen3:30b-a3b-instruct-2507-q4_K_M` | Modelo local de Elo |
| `SUITE_DEMO_BIDS` | `~/datos/ds000114` | Datos públicos del caso de demostración |

También necesita `dcm2niix` y `tcsh` en el PATH, y `storescu` de dcmtk si va a mandar series al PACS. Para el PACS
hay que agregar esto al `config.json`:

```json
"pacs": {"host": "…", "puerto": 104, "aet": "SUITEFMRI", "aec": "PACS"}
```

### HTTPS dentro de una red privada

Chrome y Edge sólo dejan elegir el monitor del paciente en un contexto seguro (`https://` o `localhost`). Si la
consola se abre desde otra computadora, se puede poner HTTPS con Tailscale:

```bash
tailscale serve --bg --https=8791 http://127.0.0.1:8790
```

La consola queda en `https://<máquina>.<red>.ts.net:8791/app/`. Sin HTTPS, se sirve en la misma laptop con
`python app/servir.py` (`http://localhost:8765`).

## Estructura del repositorio

| Carpeta | Contenido |
|---|---|
| [`app/`](../app/) | Interfaz web: consola (`index.html`), ventana del paciente, copiloto, página de análisis, `servir.py` y el manual (`LEEME.txt`). `rutina.js` lleva las tareas del plan a la consola y `equipo.js` guarda los tiempos del resonador y los lee de un DICOM o de una ExamCard. |
| [`pipeline/`](../pipeline/) | Servidor de análisis, `suite.py` y sus etapas: `qc_bold`, `enmascarar`, `p2_lateralidad`, `p3_tractos`, `p4_dicom`, `p5_reporte`, `p6_bisturi`, `p7_reposo`, `p9_fsl` (segunda vía con FSL FEAT). |
| [`tareas/`](../tareas/) | GLM de tareas con AFNI, figuras, visor y reporte de nilearn. |
| [`caja_trigger/`](../caja_trigger/) | Esquema, lista de piezas y firmware de la caja de sincronía. |
| [`validacion/`](../validacion/) | Comparación con FSL: `feat_vs_afni.py` (tareas contra FEAT) y `melodic_vs_semillas.py` (reposo contra MELODIC). |
| [`marca/`](../marca/) | Logo (`generar_marca.py`) y animaciones. |
| [`demo/`](../demo/) | Plantilla del reporte y guion de la demostración. |
| [`docs/`](.) | Imágenes del README (`img/`) y los scripts que las generan (`render/`). `render/renderizar.sh` las rehace todas. |
| [`pruebas/`](../pruebas/) | Pruebas de interfaz con Playwright. |

El repositorio no guarda NIfTI, DICOM, tractos, casos ni la configuración con la clave.

## Formato de `caso.json`

El servidor lo arma con lo que sube la página de análisis.

```json
{
  "id": "…", "etiqueta": "VOL01", "blur": 4,
  "t1": "entradas/t1",
  "corridas": [
    {"nombre": "Lenguaje · palabras", "dominio": "lenguaje|motor|visual|reposo", "paradigma": "verbos",
     "bold": "entradas/bold0", "events": "entradas/bold0_events.tsv",
     "sidecar": "opcional .json BIDS", "tr": 2.0, "nombres": {"Task": "Verbos"}},
    {"nombre": "Reposo", "dominio": "reposo", "bold": "entradas/bold1", "tr": 2.0}
  ],
  "dwi": "entradas/dwi"  |  {"dwi": "…nii.gz", "bval": "…", "bvec": "…"}  |  null,
  "b0_inverso": "entradas/b0_pa",          opcional: b0 con la fase invertida, para topup
  "lesion": "entradas/lesion"  |  "simulada",
  "paciente": "ANON^VOL01", "descripcion": "texto", "limites": "texto"
}
```

Las rutas pueden ser relativas al caso o absolutas, y cada entrada puede ser una carpeta DICOM, un zip o un NIfTI.
Las corridas de reposo no llevan `events`.

## API del servidor

Todo lo que está bajo `/api` pide la cabecera `X-Clave`.

| Método y ruta | Qué hace |
|---|---|
| `GET /app/…` | La interfaz (`app/`); `/` redirige a la consola. |
| `GET /nombre` | Nombre MagicDNS de la máquina (público; sirve para armar la liga HTTPS). |
| `GET /api/salud` | Estado del servidor, si hay demo, si hay PACS configurado y la cola. |
| `POST /api/demo` | Crea y encola el caso de demostración. |
| `POST /api/asistente` | Pregunta para Elo (`pregunta`, `charla`, `donde`). Regresa `respuesta`, `accion` y, si describe una lesión, `lesion`. No guarda nada. |
| `POST /api/casos` | Crea un caso con sus corridas (JSON) y regresa el `id`. |
| `PUT /api/casos/<id>/archivos/<rol>/<archivo>` | Sube un archivo; el rol es `t1`, `dwi`, `lesion` o `bold<n>`. |
| `POST /api/casos/<id>/analizar` | Revisa que esté todo y encola el análisis. |
| `GET /api/casos/<id>/estado` | `estado.json` con cada etapa. |
| `GET /api/casos/<id>/dicom.zip` | Las series DICOM en un zip. |
| `POST /api/casos/<id>/pacs` | Manda las series al PACS configurado. |
| `GET /casos/<id>/reporte/…` | El reporte del caso. |

## Salidas en disco

```
~/casos/suite/<id>/
  caso.json  estado.json  suite.log  logs/<etapa>.log
  entradas/  nifti/  bids/      lo que se subió y sus conversiones
  anat.nii.gz                   T1 en el marco de AFNI; todo lo demás se refiere a él
  mapas/t_<cond>.nii.gz         mapas t de tarea y su versión recortada (_par)
  mapas/reposo<n>/              r_motor, r_lenguaje (z) y reposo.json
  lateralidad/lateralidad.json
  tractos/                      <haz>.tck, densidad_<haz>.nii.gz, eddy.nii.gz y sus reportes, metricas.json (enlace a la caché)
  bisturi/                      bisturi.json, lesion.nii.gz
  dicom/9100_color/  dicom/9101_navegacion/
  reporte/index.html + datos/
```
