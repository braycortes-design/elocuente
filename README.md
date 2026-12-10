<p align="center"><img src="marca/marca_animada.svg" width="88" alt="Logo de Elocuente"></p>

<h1 align="center">Elocuente</h1>

<p align="center">
Planeación prequirúrgica abierta con fMRI y tractografía para los resonadores Philips Ambition X 1.5 T e Ingenia 3 T:<br>
del protocolo al reporte y a las series DICOM, sin que los datos salgan del hospital.
</p>

<p align="center"><img src="docs/img/giro.webp" width="100%" alt="Cerebro real en vidrio oscuro con el tracto corticoespinal, el fascículo arqueado y el mapa de lenguaje, girando"></p>

> [!IMPORTANT]
> **Demostración, no diagnóstico.** Ninguna salida está validada para uso clínico. Cada imagen DICOM lleva la
> leyenda «NO DIAGNÓSTICO - DEMOSTRACIÓN».

Todas las imágenes de esta página salen de **datos públicos de OpenNeuro** (ds000114 y ds000030, licencia CC0)
procesados con la propia suite y renderizados en Blender: corteza, mapas y fibras reales, ninguna de un paciente.
Se regeneran con [`docs/render/renderizar.sh`](docs/render/renderizar.sh).

---

## Índice

1. [Empezar](#empezar): de cero a un primer reporte, en siete pasos
2. [Un estudio, de principio a fin](#un-estudio-de-principio-a-fin): antes, durante y después del resonador
3. [Cómo está conectado](#cómo-está-conectado)
4. [El pipeline](#el-pipeline): las nueve etapas
5. Métodos
   - [Cómo se hace el mapa](#cómo-se-hace-el-mapa) (fMRI de tareas)
   - [Reposo](#reposo)
   - [Lateralidad del lenguaje](#lateralidad-del-lenguaje)
   - [Tractografía](#tractografía)
   - [Bisturí virtual](#bisturí-virtual)
   - [Control de calidad](#control-de-calidad)
6. [Caja de trigger](#caja-de-trigger): sincronía con el resonador
7. [Lo que se entrega](#lo-que-se-entrega): reporte y series DICOM
8. Referencia técnica
   - [Dependencias](#dependencias) · [Estructura del repositorio](#estructura-del-repositorio) · [Formato de `caso.json`](#formato-de-casojson)
   - [API del servidor](#api-del-servidor) · [Salidas en disco](#salidas-en-disco) · [Límites conocidos](#límites-conocidos) · [Referencias](#referencias)

---

## Empezar

Elocuente tiene tres piezas: una **consola** que corre en la laptop del cuarto de control, un **servidor de
análisis** Linux dentro de la red del hospital y una **caja de trigger** que conecta el resonador con la laptop.
Una sola computadora puede hacer de consola y servidor si así se prefiere.

**1. Lo que se necesita**

- Servidor de análisis: Linux (Ubuntu 22.04 o 24.04, ARM64 o x86-64), con memoria holgada: FNIRT y la
  tractografía usan varios GB. No necesita GPU ni internet una vez instalado.
- Laptop del cuarto de control: Chrome o Edge (eligen solos el monitor del paciente) y un monitor extendido
  o proyector hacia el bore.
- Para la sincronía: la caja de trigger del paso 6, hecha con piezas comunes (Raspberry Pi Pico, optoacoplador H11L1, conector BNC).

**2. Instalar las herramientas de neuroimagen en el servidor**

[AFNI](https://afni.nimh.nih.gov/pub/dist/doc/htmldoc/background_install/main_toc.html) y
[FSL](https://fsl.fmrib.ox.ac.uk/fsl/docs/install/) con sus instaladores oficiales; además:

```bash
sudo apt install dcm2niix tcsh dcmtk
```

**3. Clonar el repositorio y crear los entornos de Python**

```bash
git clone <url-del-repositorio> elocuente && cd elocuente
python3 -m venv ~/venvs/dipy  && ~/venvs/dipy/bin/pip install dipy nibabel numpy scipy
python3 -m venv ~/venvs/hdlab && ~/venvs/hdlab/bin/pip install pydicom pillow nibabel numpy scipy
python3 -m venv ~/venvs/afni  && ~/venvs/afni/bin/pip install nilearn nibabel numpy scipy matplotlib
```

Si las rutas no coinciden con las de [Dependencias](#dependencias), se indican con variables de entorno:

```bash
export SUITE_PYA=~/venvs/afni/bin/python SUITE_AFNI=~/abin SUITE_FSL=~/fsl
```

**4. Arrancar el servidor de análisis**

```bash
python3 pipeline/servidor_analisis.py
```

Escucha en el puerto 8790. La primera vez crea `~/.config/suite_fmri/config.json` (permisos 600) con una
**clave** que se escribe una sola vez por navegador en la página de análisis. El servidor no debe quedar
expuesto a internet: sólo dentro de la red del hospital o de una red privada (por ejemplo, Tailscale).

**5. Probar la cadena completa sin paciente**

Con el voluntario público ds000114 de OpenNeuro (CC0):

```bash
aws s3 sync --no-sign-request s3://openneuro.org/ds000114 ~/datos/ds000114 \
  --exclude "*" --include "sub-07/ses-test/*" --include "*.json" --include "*.tsv" --include "dwi.bv*"
bash pipeline/suite_demo.sh
```

O el botón «Caso de demostración» de la página de análisis. Al terminar se abre el reporte.

**6. Armar la caja de trigger y configurar el resonador**

Piezas, esquema y firmware en [`caja_trigger/`](caja_trigger/LEEME.md); en el Philips, página din/angio,
«dispositivo ext. sincr.» = Sí. La consola marca cada pulso que llega y su desviación en milisegundos.
Detalle en [Caja de trigger](#caja-de-trigger).

**7. Primer estudio**

Abrir `http://<servidor>:8790/app/index.html` en la laptop y seguir [Un estudio, de principio a fin](#un-estudio-de-principio-a-fin):
el copiloto arma el plan, la consola proyecta los paradigmas y la página de análisis entrega el reporte.

## Un estudio, de principio a fin

**Antes.** En el **copiloto** se captura el caso: lesión, lateralidad manual, equipo. Propone paradigmas según
la ASFNR y estima la **potencia** de cada uno con un GLM simulado sobre ruido medido en el Ingenia 3 T.
Imprime la hoja del técnico.

<img src="docs/img/app_copiloto.png" width="100%" alt="Copiloto prequirúrgico: caso, regiones en riesgo, orden de la sesión y potencia estimada de cada paradigma">

**Durante.** La **consola** proyecta los paradigmas al paciente en un monitor extendido, con el recuadro
ajustado a la pantalla del bore (tamaño, posición, volteo). La **caja de trigger** convierte cada pulso del
resonador en una tecla, y la consola guarda los tiempos reales de cada bloque en `events.tsv`.

<img src="docs/img/app_consola.png" width="100%" alt="Consola de paradigmas: biblioteca clínica, línea de tiempo de bloques y panel de la corrida con triggers">

**Después.** «Analizar en el servidor» abre la página de análisis: se suben el BOLD de cada corrida, el T1 3D,
la difusión y, si existe, la máscara de la lesión. Las etapas se encienden una tras otra y al final se abre
el reporte.

<img src="docs/img/app_analisis.png" width="100%" alt="Página de análisis: corridas de la consola a la izquierda, etapas del pipeline avanzando a la derecha">

## Cómo está conectado

```mermaid
%%{init: {'theme':'base','themeVariables':{'background':'#0a0f12','primaryColor':'#11191d','primaryTextColor':'#dfe6e9','primaryBorderColor':'#2fa3ae','lineColor':'#4c8f96','secondaryColor':'#161f24','tertiaryColor':'#0d1418','clusterBkg':'#0d1418','clusterBorder':'#24323a','edgeLabelBackground':'#0a0f12','fontSize':'15px'}}}%%
flowchart LR
  subgraph cuarto["Cuarto de control"]
    direction TB
    MR["Philips Ambition X 1.5 T<br>o Ingenia 3 T"] -- "pulso TTL en cada TR" --> CAJA["Caja de trigger<br>H11L1 + Raspberry Pi Pico"]
    CAJA -- "tecla USB" --> CON["Consola<br>laptop sin internet"]
    CON -- "monitor extendido" --> PAC["Pantalla del bore"]
  end
  subgraph red["Red del hospital"]
    direction TB
    SRV["Servidor de análisis<br>Linux, puerto 8790"]
  end
  MR -- "DICOM del estudio" --> SRV
  CON -- "events.tsv y corridas" --> SRV
  SRV -- "reporte web" --> REP["Neurorradiología"]
  SRV -- "series 9100 y 9101" --> PACS["PACS y navegador quirúrgico"]
```

- La **consola** corre en la laptop del cuarto de control, sin internet. En Chrome y Edge elige el monitor
  del paciente con la Window Management API; en Safari y Firefox hay modo manual.
- El **servidor de análisis** (`pipeline/servidor_analisis.py`, puerto 8790) corre en cualquier Linux de la red
  del hospital. Sólo debe ser accesible dentro de esa red o de una red privada, y pide la cabecera `X-Clave` en
  toda la API.
- Los resultados vuelven como un **reporte web** y como **series DICOM** que se descargan en zip o se
  envían al PACS con `storescu`.

## El pipeline

```mermaid
%%{init: {'theme':'base','themeVariables':{'background':'#0a0f12','primaryColor':'#11191d','primaryTextColor':'#dfe6e9','primaryBorderColor':'#2fa3ae','lineColor':'#4c8f96','secondaryColor':'#161f24','tertiaryColor':'#0d1418','clusterBkg':'#0d1418','clusterBorder':'#24323a','edgeLabelBackground':'#0a0f12','fontSize':'15px'}}}%%
flowchart TD
  A["Recibir y convertir<br>dcm2niix"] --> B["Control de calidad del BOLD<br>qc_bold.py"]
  B -- "tarea" --> C["GLM por corrida<br>afni_proc + 3dREMLfit"]
  B -- "reposo apto" --> R["Conectividad de semilla<br>p7_reposo.py"]
  B -. "reposo sin señal fisiológica" .-> X["Bloqueada"]
  C --> D["Parénquima<br>FSL bet + fast"]
  R --> D
  D --> E["Lateralidad<br>T1 a MNI, ROIs de Harvard-Oxford"]
  A -- "difusión" --> F["Tractografía CSD<br>DIPY"]
  E --> G["Bisturí virtual<br>p6_bisturi.py"]
  F --> G
  G --> H["Series DICOM<br>color y 12 bit"]
  H --> I["Reporte<br>NiiVue 3D"]
```

`pipeline/suite.py CASO` lee `CASO/caso.json` y escribe `CASO/estado.json` después de cada cambio; la
página de análisis lo consulta cada segundo. Una etapa que no aplica se omite y dice por qué (sin lenguaje
no hay lateralidad; sin difusión no hay tractos).

| # | Etapa | Herramienta | Qué hace |
|:-:|---|---|---|
| 1 | Recibir y convertir | `dcm2niix -ba y` | DICOM, zip o NIfTI → NIfTI anonimizado con su JSON. Avisa si el TR del DICOM no coincide con el de la consola. |
| 2 | Control de calidad | `qc_bold.py` | Sobre el BOLD crudo. Un **reposo** sin fluctuaciones fisiológicas se **bloquea**. |
| 3 | fMRI por corrida | `tareas/fmri_tareas.py` | GLM de cada tarea en el espacio del T1 del paciente. |
| 3′ | Reposo | `p7_reposo.py` | Preprocesamiento propio y mapas motor y de lenguaje por conectividad de semilla. |
| 4 | Parénquima | FSL `bet` + `fast` | Sustancia gris + blanca; todo mapa se recorta ahí. |
| 5 | Lateralidad | FLIRT + FNIRT, `p2_lateralidad.py` | LI del lenguaje en ROIs de Harvard-Oxford llevadas al paciente. |
| 6 | Tractos | DIPY, `p3_tractos.py` | CST y fascículo arqueado, ambos lados, con CSD probabilística. |
| 7 | Bisturí virtual | `p6_bisturi.py` | Distancias lesión ↔ cada activación, red y haz. |
| 8 | DICOM | `p4_dicom.py` | Serie color para PACS y serie de 12 bit para neuronavegación. |
| 9 | Reporte | `p5_reporte.py` | Visor NiiVue 3D, bisturí, lateralidad, reposo, tractos, calidad y método. |

Lo caro (GLM, preprocesamiento del reposo, segmentación, registro al MNI y tractografía) se guarda en
`SUITE_CACHE` con una huella de la entrada. Si la misma serie vuelve a llegar se reutiliza y la etapa lo dice.

---

## Cómo se hace el mapa

<img src="docs/img/bold_senal.webp" width="100%" alt="Corte del EPI real reproduciéndose volumen a volumen con una cruz en el vóxel del pico; a la derecha su señal se dibuja sobre el modelo de bloques">

<sub>Datos reales de un voluntario (ds000114, generación encubierta de verbos, TR 2.5 s). A la izquierda, un corte
del EPI volumen a volumen; la cruz marca el vóxel que más sigue a la tarea. A la derecha, su señal (27 vóxeles
alrededor, sin deriva lenta) se dibuja sobre el modelo: los bloques de tarea convolucionados con la respuesta
hemodinámica. Correlación r = 0.90.</sub>

Para cada corrida de tarea, `afni_proc.py` con bloques `tshift align volreg blur mask scale regress`:

- **Tiempo de corte** con el `SliceTiming` del DICOM, si viene.
- **Registro EPI → T1** con costo `lpc+ZZ`, `-giant_move` y `-check_flip`, que detecta un volteo
  izquierda-derecha entre EPI y T1.
- **Movimiento** al volumen con menos atípicos, concatenado con el registro en **una sola interpolación**
  a 2 mm; calcula el tSNR.
- **Suavizado** gaussiano de 4 mm FWHM, **máscara** EPI∩T1 y **escala** a % de cambio de señal.

- **Modelo.** Cada condición es un bloque (`BLOCK(duración,1)`, o `dmBLOCK` si las duraciones varían)
  convolucionado con la respuesta hemodinámica. Lleva además 6 parámetros de movimiento por corrida y
  deriva lenta. Se estima con **REML y ruido ARMA(1,1)** (`3dREMLfit`). Se **censuran** los volúmenes con
  movimiento > 0.3 mm o > 5 % de voxeles atípicos.
- **Contraste.** Tarea − control activo (p. ej. palabras − símbolos) si la corrida lo tiene. Si no, cada
  condición contra el reposo: es el mapa motor clínico habitual y da la somatotopía dedos / pie / labios.
- **Umbral.** t crítico para **p < 0.001 bilateral** con los grados de libertad del modelo y **clúster ≥ 160 mm³**.
- **Recorte.** El mapa se multiplica por la máscara de sustancia gris + blanca de FAST. Lo que queda fuera
  (venas piales, LCR de los surcos) se quita, y el reporte dice cuánto fue.
- **Qué se reporta.** El pico, el volumen sobre el umbral, el LI y la distancia del pico al haz que le
  corresponde: lenguaje → arqueado del hemisferio dominante; mano y pie → CST del lado del pico. La cara
  va por la vía corticobulbar, que no se reconstruye.

<img src="docs/img/bold_pasos.png" width="100%" alt="Cuatro paneles del mismo corte: EPI alineado al T1, mapa de tSNR, t de verbos sin umbral y mapa final con umbral">

<sub>Del EPI al mapa, en el mismo corte del T1: (1) el EPI ya alineado, con el movimiento y el registro en un solo
remuestreo; (2) el tSNR, qué tan estable es la señal en el tiempo; (3) la t del contraste sin umbral; (4) lo que
sobrevive a p < 0.001 bilateral y clúster ≥ 160 mm³, recortado a sustancia gris y blanca. Convención radiológica:
la derecha del paciente (D) a la izquierda.</sub>

<p>
<img src="docs/img/superficie.jpg" width="49.5%" alt="Corteza izquierda con los mapas de verbos, dedos, pie y labios">
<img src="docs/img/somatotopia.jpg" width="49.5%" alt="Vista superior: pie medial, mano y labios lateral sobre el giro precentral">
</p>

<sub>Los cuatro mapas del mismo voluntario sobre su propia corteza: verbos en ámbar; dedos, pie y labios en tonos
fríos. Arriba se ve la somatotopía del giro precentral, del pie (medial) a los labios (lateral). El color se
desvanece cerca del umbral (umbral transparente, Allen 2012) en vez de cortar en seco.</sub>

## Reposo

<img src="docs/img/reposo.jpg" width="100%" alt="Redes motora y de lenguaje en reposo sobre corteza de vidrio, con las seis semillas en ámbar">

<sub>Reposo de otro voluntario público (ds000030, 152 volúmenes, TR 2 s) pasado por toda la suite: 129 volúmenes
útiles, 105 grados de libertad, conectividad entre manos r = 0.75. Turquesa: red motora; ámbar: red de lenguaje;
puntos: las seis semillas llevadas al T1.</sub>

Una corrida marcada como `reposo` pasa primero por el control de calidad. Si es apta:

1. **Preprocesamiento** (`p7_reposo.py preproc`, AFNI) en el espacio del paciente. Bloques
   `despike tshift align volreg blur mask scale regress`. Regresores: 12 parámetros de movimiento (con
   derivadas), señal de sustancia blanca erosionada (`WMe`) y 3 componentes principales del LCR erosionado
   (`CSFe`). Censura a 0.2 mm o 5 % de atípicos. **Pasa altas de 0.01 Hz** en el mismo paso (`3dTproject`).
   Sin pasa bajas a propósito: en una corrida clínica de 150–250 volúmenes, el pasabanda 0.01–0.1 Hz deja
   muy pocos grados de libertad.
2. **Semillas** (`p7_reposo.py mapas`). Esferas de 6 mm definidas en MNI y llevadas al T1 con la inversa
   de FNIRT. Motor: perilla de la mano, ambos lados. Lenguaje: IFG y STG posterior, ambos lados y con el
   mismo peso, para que la red no parta sesgada hacia un hemisferio.
3. **Mapa.** La serie de cada red es la media de sus semillas. Se calcula r de Pearson voxel a voxel sobre
   los volúmenes no censurados y **z = atanh(r)·√(gl − 3)**. Los **gl** son el menor entre los que deja la
   regresión y el **número efectivo de muestras de Bartlett**, N / (1 + 2·Σ ρ<sub>semilla</sub>(k)·ρ<sub>voxel</sub>(k)):
   dos series lentas se parecen por azar más que dos series blancas, y esto lo descuenta. Se umbraliza como
   la tarea (z > 3.29, p < 0.001).
4. **LI en reposo.** Bootstrap ponderado por umbral, **excluyendo 10 mm alrededor de cada semilla** (si no,
   la autocorrelación local de la semilla infla su lado).
5. **Control.** La conectividad entre ambas manos debe superar r = 0.4. Si no, la etapa avisa.

Los mapas de reposo entran como capas propias (color turquesa) en el visor, en el bisturí virtual y en las
series DICOM. El pico de un mapa de semilla es la propia semilla, así que **no** se usa para medir distancia
pico → haz. Si no hay tarea de lenguaje, la etapa de lateralidad informa el LI en reposo como orientativo.
**El reposo complementa la tarea, no la sustituye.**

## Lateralidad del lenguaje

- T1 → MNI152 con FSL (BET, FLIRT de 12 grados, FNIRT) y su inversa. Se calcula una vez por T1 y lo
  comparten la lateralidad y el reposo.
- ROIs de Harvard-Oxford (probabilidad máxima, umbral 25 %) partidas en izquierda y derecha por la x de MNI y
  llevadas al paciente. **Frontal:** IFG pars opercularis y triangularis. **Temporoparietal:** STG y MTG
  posteriores, supramarginal y angular.
- **LI = (I − D) / (I + D).** Por **bootstrap ponderado por umbral** (Wilke y Lidzba 2007) y, para comparar,
  por conteo de voxeles al umbral del reporte. +1 izquierdo, −1 derecho, |LI| < 0.2 bilateral. El reporte
  dibuja la curva LI–umbral: una dominancia sólida no depende del corte.

## Tractografía

<img src="docs/img/tractos.jpg" width="100%" alt="Tracto corticoespinal y fascículo arqueado de ambos lados, coloreados por dirección">

<sub>CST y arqueado de ambos lados en el voluntario de ds000114, con la convención de color por dirección
de las fibras: rojo izquierda-derecha, verde anteroposterior, azul craneocaudal.</sub>

1. Máscara (`median_otsu`) y tensor: la FA sirve para registrar y como criterio de parada.
2. FA → FMRIB58 con FNIRT e inversa: el atlas JHU de tractos cae en el espacio de la difusión.
3. **CSD** (Tournier 2007) con respuesta automática; en datos multicapa se elige la capa (`--shell`).
4. Seguimiento **probabilístico** sembrado dentro de cada tracto del atlas (probabilidad > 25 %).
5. **Filtro anatómico.** La fibra debe quedarse en el territorio y tocar los dos extremos: CST de tronco a
   corteza; arqueado de frontal a temporal.
6. Registro rígido b0 → T1 por información mutua. Las fibras se entregan en mm del T1 (`.tck`), con un mapa
   de densidad por haz.

## Bisturí virtual

<img src="docs/img/bisturi.jpg" width="100%" alt="Lesión simulada roja vista por una ventana en la corteza, con márgenes de 5 y 10 mm, el mapa de la mano y el CST izquierdo">

<sub>Lesión <b>simulada</b> de 2.1 mL en el voluntario de ds000114, vista por una ventana abierta en la corteza.
Los anillos marcan 5 mm (rojo) y 10 mm (ámbar) desde su borde. Distancias medidas borde a borde: 2.4 mm al mapa
de dedos (riesgo alto) y 7.8 mm al CST izquierdo (intermedio).</sub>

- **Estructuras elocuentes:** cada mapa de tarea y de reposo sobre su umbral dentro del parénquima, y cada
  haz reconstruido (todo voxel con al menos una fibra, un criterio conservador).
- **Lesión:** una máscara NIfTI dibujada sobre el T1 de ese mismo estudio (ITK-SNAP, 3D Slicer) que se
  sube en el campo «Lesión». Se lleva a la rejilla del T1 por coordenadas de mundo.
- Para cada estructura: **distancia mínima borde a borde** (transformada de distancia euclidiana en mm,
  respetando el tamaño de voxel), volumen dentro de la lesión y el par de puntos más cercanos.
- **Riesgo:** alto < 5 mm · intermedio 5–10 mm · bajo > 10 mm.
- **En vivo:** las superficies viajan al visor submuestreadas a 2 mm (int16 en base64). La cruz del visor
  es la punta del bisturí y mide la distancia a cada estructura, con un error de alrededor de 1 mm. Un clic
  en una fila de la tabla salta al punto más cercano, y el margen de resección (0–20 mm) dice qué se alcanza.
- **En DICOM:** el contorno de la lesión va en rojo sólo en la serie de color.

## Control de calidad

Antes de procesar, `qc_bold.py` mide sobre el NIfTI crudo: tSNR, autocorrelación a 1 TR, correlación
entre voxeles vecinos y fracción de potencia entre 0.01 y 0.1 Hz. Un **reposo** con autocorrelación o
vecinos < 0.10 se bloquea: con él, un mapa de semilla dibujaría ruido con forma de cerebro. En una tarea
ese filtro no decide, porque un GLM de bloques funciona aun con ruido blanco; ahí mandan la potencia del
diseño (copiloto) y el control de calidad de AFNI (movimiento, censura, Dice EPI-T1).

---

## Caja de trigger

<img src="docs/img/caja_pulso.webp" width="100%" alt="Animación: un pulso de luz llega por el cable coaxial, entra por el BNC, cruza el optoacoplador H11L1, llega a la Raspberry Pi Pico, enciende el LED del frente y sale por el cable USB">

<sub>Un TR, en bucle (2.5 s): el pulso TTL del resonador entra por el BNC, cruza el H11L1 (el resonador y la
computadora nunca se tocan eléctricamente), la Pico lo lee, enciende el LED del frente y lo manda a la consola
por USB como una tecla.</sub>

<img src="docs/img/caja.jpg" width="100%" alt="Caja de trigger abierta en vista explotada: conector BNC, placa con el optoacoplador H11L1, Raspberry Pi Pico y cable USB">

<sub>Modelo ilustrativo de la caja (vista explotada): BNC aislado a la izquierda, placa perforada con el H11L1,
resistencias y diodo de protección, Raspberry Pi Pico a la derecha, LED y botón de prueba en el frente.</sub>

En el Philips, página din/angio: «dispositivo ext. sincr.» = Sí, «inicio en din.» = 1,
«intervalo (din.)» = 1 (IFU Ingenia Ambition R12.1, p. 950). El pulso TTL (4 V, 5 µs) entra por un
optoacoplador H11L1 a una Raspberry Pi Pico, que lo entrega a la consola como tecla USB o por puerto serie.
El optoacoplador separa eléctricamente el resonador de la computadora. La consola muestra cada pulso y su
desviación en milisegundos. Esquema de conexiones, piezas y firmware en [`caja_trigger/`](caja_trigger/LEEME.md),
con un generador de pulsos para ensayar sin resonador.

## Lo que se entrega

<img src="docs/img/app_reporte.png" width="100%" alt="Reporte web: visor NiiVue en tres planos y 3D, lateralidad del lenguaje, motor y tractos">

<sub>Reporte del voluntario de ds000114: visor de tres planos y 3D, curva de lateralidad, tabla motora y tractos.</sub>

- **Reporte** (`reporte/index.html`): visor NiiVue con 3 planos y 3D, capas, umbral en vivo, tractos y
  lesión; bisturí virtual; lateralidad con su curva; motor; reposo; distancia pico → haz; control de
  calidad; series exportadas; método y límites.
- **Serie 9100, color:** Secondary Capture RGB (T1 en gris, mapas en escala caliente, tractos en color,
  contorno de la lesión) para verla en cualquier PACS.
- **Serie 9101, navegación:** MR monocromo de 12 bit con activación y tractos grabados a intensidad máxima,
  para Brainlab o StealthStation.
- Las dos con el `FrameOfReferenceUID` del T1.

---

## Dependencias

Rutas que usa `pipeline/suite.py`; cada una se cambia con su variable de entorno.

| Variable | Por defecto | Para qué |
|---|---|---|
| `SUITE_AFNI` | `~/abin` | `afni_proc.py`, `3dREMLfit`, `3dTproject`, `3dAFNItoNIFTI` |
| `SUITE_FSL` | `~/fsl` | `bet`, `fast`, `flirt`, `fnirt`, `applywarp` |
| `SUITE_PYA` | `~/miniconda/envs/hippunfold24/bin/python` | Python con nilearn y AFNI en el PATH (tarea y preprocesamiento del reposo) |
| `SUITE_PYD` | `~/venvs/dipy/bin/python` | DIPY, nibabel, scipy (parénquima, lateralidad, mapas de reposo, tractos, bisturí, reporte) |
| `SUITE_PYH` | `~/venvs/hdlab/bin/python` | pydicom y Pillow (series DICOM) |
| `SUITE_CACHE` | `~/casos/suite_cache` | Caché de lo caro (GLM, segmentación, registro, tractos) |
| `SUITE_HILOS` | `16` | Hilos para AFNI, FSL y DIPY |
| `SUITE_DEMO_BIDS` | `~/datos/ds000114` | Datos públicos del caso de demostración |

Además: `dcm2niix` y `tcsh` en el PATH, y `storescu` de dcmtk si se envía al PACS. Para el PACS se agrega
`"pacs": {"host": "…", "puerto": 104, "aet": "SUITEFMRI", "aec": "PACS"}` al `config.json`.

<details>
<summary><b>HTTPS dentro de una red privada</b> (para que la consola elija monitores desde otra computadora)</summary>

El navegador sólo deja elegir monitores en un contexto seguro (`https://` o `localhost`). Con Tailscale:

```bash
tailscale serve --bg --https=8791 http://127.0.0.1:8790
```

y la consola queda en `https://<máquina>.<red>.ts.net:8791/app/`. Sin HTTPS, la consola se sirve en la propia
laptop con `python app/servir.py` (`http://localhost:8765`).
</details>

## Estructura del repositorio

| Carpeta | Qué hay |
|---|---|
| [`app/`](app/) | Interfaz web: consola (`index.html`), ventana del paciente, copiloto, página de análisis, `servir.py`, manual (`LEEME.txt`). |
| [`pipeline/`](pipeline/) | Servidor de análisis, `suite.py` y sus etapas: `qc_bold`, `enmascarar`, `p2_lateralidad`, `p3_tractos`, `p4_dicom`, `p5_reporte`, `p6_bisturi`, `p7_reposo`. |
| [`tareas/`](tareas/) | GLM de tareas con AFNI, figuras, visor y reporte de nilearn. |
| [`caja_trigger/`](caja_trigger/) | Esquema, lista de piezas y firmware de la caja de sincronía. |
| [`marca/`](marca/) | Logo (generado con `generar_marca.py`) y animaciones. |
| [`demo/`](demo/) | Plantilla del reporte y guion de la demostración. |
| [`docs/`](docs/) | Imágenes del README (`img/`) y cómo se hacen (`render/`): mallas desde datos públicos, escenas de Blender, figura de la señal. `docs/render/renderizar.sh` las regenera. |
| [`pruebas/`](pruebas/) | Pruebas de interfaz con Playwright. |

No se versionan datos: NIfTI, DICOM, tractos, casos, la configuración con la clave ni el material de entrega.

## Formato de `caso.json`

<details>
<summary>Lo arma el servidor a partir de lo que sube la página de análisis</summary>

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
  "lesion": "entradas/lesion"  |  "simulada",
  "paciente": "ANON^VOL01", "descripcion": "texto", "limites": "texto"
}
```

Las rutas son relativas al caso o absolutas; cada entrada puede ser una carpeta DICOM, un zip o un NIfTI.
Una corrida de reposo no lleva `events`.
</details>

## API del servidor

<details>
<summary>Todo bajo <code>/api</code> pide la cabecera <code>X-Clave</code></summary>

| Método y ruta | Qué hace |
|---|---|
| `GET /app/…` | La interfaz (`app/`); `/` redirige a la consola. |
| `GET /nombre` | Nombre MagicDNS de la máquina (público; lo usa el hub para la liga HTTPS). |
| `GET /api/salud` | Estado del servidor, demo disponible, PACS configurado, cola. |
| `POST /api/demo` | Crea y encola el caso de demostración. |
| `POST /api/casos` | Crea un caso con sus corridas (JSON) y devuelve el `id`. |
| `PUT /api/casos/<id>/archivos/<rol>/<archivo>` | Sube un archivo; rol `t1`, `dwi`, `lesion` o `bold<n>`. |
| `POST /api/casos/<id>/analizar` | Revisa que esté todo y encola el análisis. |
| `GET /api/casos/<id>/estado` | `estado.json` con cada etapa. |
| `GET /api/casos/<id>/dicom.zip` | Las series DICOM en zip. |
| `POST /api/casos/<id>/pacs` | Envía las series al PACS configurado. |
| `GET /casos/<id>/reporte/…` | El reporte del caso. |
</details>

## Salidas en disco

<details>
<summary>Qué deja cada caso</summary>

```
~/casos/suite/<id>/
  caso.json  estado.json  suite.log  logs/<etapa>.log
  entradas/  nifti/  bids/      lo que se subió y sus conversiones
  anat.nii.gz                   T1 en el marco de AFNI (referencia de todo lo demás)
  mapas/t_<cond>.nii.gz         mapas t de tarea y su versión recortada (_par)
  mapas/reposo<n>/              r_motor, r_lenguaje (z) y reposo.json
  lateralidad/lateralidad.json
  tractos/ → caché              <haz>.tck, densidad_<haz>.nii.gz, metricas.json
  bisturi/                      bisturi.json, lesion.nii.gz
  dicom/9100_color/  dicom/9101_navegacion/
  reporte/index.html + datos/
```
</details>

## Límites conocidos

- Falta la validación local: escanear sujetos en el Ambition X y el Ingenia con la caja de trigger y
  comparar contra la referencia (FSL FEAT, IViewBOLD de Philips, mapeo cortical directo).
- Difusión sin corrección de corrientes de Foucault ni de distorsión por susceptibilidad.
- El LI de una sola tarea no sustituye el Wada ni el mapeo cortical directo. La ausencia de fibras no
  prueba la ausencia del haz.
- La vía corticobulbar (cara, boca) no se reconstruye.
- Los mapas de reposo dependen de semillas fijas en MNI: una lesión que deforme mucho la anatomía puede
  desplazarlas. Revisar dónde cayeron (`reposo.json` guarda su posición en el paciente).
- Envío a PACS e importación en el navegador quirúrgico, sin probar en el hospital.

## Referencias

- Cox RW. AFNI: software for analysis and visualization of functional magnetic resonance neuroimages. *Comput Biomed Res* 1996.
- Jenkinson M, et al. FSL. *NeuroImage* 2012.
- Garyfallidis E, et al. DIPY, a library for the analysis of diffusion MRI data. *Front Neuroinform* 2014.
- Tournier JD, et al. Robust determination of the fibre orientation distribution in diffusion MRI. *NeuroImage* 2007.
- Wilke M, Lidzba K. LI-tool: a new toolbox to assess lateralization in functional MR-data. *J Neurosci Methods* 2007.
- Black DF, et al. ASFNR-recommended fMRI paradigm algorithms for presurgical language assessment. *AJNR* 2017.
- Biswal B, et al. Functional connectivity in the motor cortex of resting human brain using echo-planar MRI. *Magn Reson Med* 1995.
- Jo HJ, et al. Mapping sources of correlation in resting state FMRI, with artifact detection and removal. *NeuroImage* 2010.
- Rorden C, et al. NiiVue: visor web de neuroimagen (github.com/niivue/niivue).

---

<p align="center"><img src="marca/marca_oscuro.svg" width="44" alt="Logo de Elocuente"></p>
<p align="center"><b>Elocuente</b> by RadCortex<br><sub>Repositorio privado · licencia por definir</sub></p>
