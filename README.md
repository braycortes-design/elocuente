<p align="center"><img src="marca/marca_animada.svg" width="88" alt="Logo de Elocuente"></p>

<h1 align="center">Elocuente</h1>

<p align="center"><b>Español</b> | <a href="README.en.md">English</a></p>

Elocuente es una suite abierta para planear cirugía con fMRI y tractografía en los resonadores Philips Ambition X
de 1.5 T e Ingenia de 3 T. Arma el protocolo, proyecta los paradigmas sincronizados con el resonador, procesa los
estudios en un servidor dentro de la red del hospital, de donde los datos no salen, y regresa un reporte web y series
DICOM.

Hace el trabajo del software comercial de planeación con AFNI, FSL y DIPY, y en el reporte de cada mapa queda
escrito el umbral, el atlas y el modelo que se usaron.

<p align="center"><img src="docs/img/giro.webp" width="680" alt="Cerebro de un voluntario público en vidrio oscuro, con el tracto corticoespinal, el fascículo arqueado y el mapa de lenguaje, girando"></p>

> [!WARNING]
> Todavía no está validada para uso clínico. Cada imagen DICOM que genera lleva la leyenda
> "NO DIAGNÓSTICO - DEMOSTRACIÓN".

Las imágenes de esta página son de dos voluntarios sanos de OpenNeuro (ds000114 y ds000030, licencia CC0),
procesados con la misma suite.

## Contenido

1. [Lo que todavía no hace](#lo-que-todavía-no-hace)
2. [Cómo se usa](#cómo-se-usa)
3. [Requisitos del sistema](#requisitos-del-sistema)
4. [Instalación](#instalación)
5. [Qué hace cada etapa](#qué-hace-cada-etapa)
6. [fMRI de tareas](#fmri-de-tareas)
7. [Reposo](#reposo)
8. [Lateralidad del lenguaje](#lateralidad-del-lenguaje)
9. [Tractografía](#tractografía)
10. [Bisturí virtual](#bisturí-virtual)
11. [Control de calidad](#control-de-calidad)
12. [Comparación con FSL](#comparación-con-fsl)
13. [Caja de trigger](#caja-de-trigger)
14. [Referencias](#referencias)

Las variables de entorno, la API, el formato de `caso.json` y los archivos de salida están en
[docs/REFERENCIA.md](docs/REFERENCIA.md).

## Lo que todavía no hace

Falta validarla en el hospital: escanear sujetos en el Ambition X y en el Ingenia con la caja de trigger y comparar
los mapas con IViewBOLD de Philips y, cuando se pueda, con el mapeo cortical directo. Contra FSL ya la comparamos con
los voluntarios públicos ([Comparación con FSL](#comparación-con-fsl)). Tampoco hemos probado el envío al PACS ni la
importación en el navegador quirúrgico.

La distorsión por susceptibilidad de la difusión sólo se corrige si el protocolo trae un b0 con la fase invertida, y
el caso de demostración no lo tiene. La vía corticobulbar (cara y boca) no se reconstruye. Los mapas de reposo usan
semillas fijas en MNI, así que una lesión que deforme mucho la anatomía las puede mover; `reposo.json` guarda dónde
cayó cada una para revisarlo, y en el voluntario de prueba las del giro frontal inferior quedaron a 7 y 8 mm de la
red de lenguaje que encontró el ICA. El LI de una sola tarea no sustituye al Wada ni al mapeo cortical directo, y
que no salgan fibras no prueba que el haz no esté.

## Cómo se usa

<img src="docs/img/conexion.svg" width="100%" alt="El resonador manda un pulso TTL a la caja de trigger, que lo pasa como tecla USB a la consola; la consola proyecta en la pantalla del bore. El DICOM del estudio y events.tsv llegan al servidor de análisis, que entrega el reporte web y las series al PACS">

Antes del estudio capturamos en el copiloto la lesión, la lateralidad manual y el equipo. Con eso propone paradigmas según los algoritmos de la ASFNR, estima la potencia de cada uno con un GLM simulado sobre
ruido medido en el Ingenia 3 T e imprime la hoja para el técnico.

La rutina que resulta se ajusta ahí mismo (quitar, agregar, ordenar, repetir) y pasa completa a la consola con **Usar en la sesión**. Un paradigma propio entra solo cuando dice qué regiones evalúa. La duración de cada tarea sale de sus bloques y del TR. Los tiempos de las demás secuencias son estimados hasta que los corriges o los lees de una ExamCard de Philips o de la cabecera DICOM de un estudio de tu equipo, y la tabla indica el origen de cada uno.

El [atlas 3D del Copiloto](app/copiloto.html) permite marcar varios puntos en ambos hemisferios y revisar la combinación de regiones. Cuando la anatomía admite varias interpretaciones se pide precisar la región. Las propuestas de paradigmas y vías proceden de [las reglas de Elocuente](app/copiloto_reglas.js). Las marcas pertenecen a la plantilla y no delimitan la lesión ni localizan fibras del paciente.

Elo, el ayudante que vive junto al botón que sigue, dice qué sigue, contesta dudas de uso y señala el botón que buscas. Con la Spark conectada contesta un modelo local; sin ella busca en su manual. También puede decirlo en voz alta, si la app trae sus grabaciones, que no van en este repositorio. No interpreta estudios, y durante la corrida no se mueve ni toma el teclado ([cómo funciona](escritorio/LEEME.md#elo-el-ayudante)).

En la [aplicación para Mac y Windows](escritorio/LEEME.md), abre **Planear → Planear desde la RM previa**. Basta con el T1 3D y el FLAIR 3D del mismo estudio. Puedes girar el cerebro, revisar la máscara provisional de hiperintensidad FLAIR y ver qué parcelas del [atlas Harvard-Oxford](https://fsl.fmrib.ox.ac.uk/fsl/docs/other/datasets.html) se superponen con ella. El Copiloto propone paradigmas y tractos de interés antes de adquirir BOLD o difusión. Comprueba el registro y los cortes y confirma las regiones para actualizar el plan.

La sección **Método para delimitar la lesión** permite dibujar a mano o, para glioma adulto, elegir un modelo nnU-Net v2 según el antecedente de tratamiento. Estos modelos requieren además T1 con contraste y T2. La [guía de la Mac](escritorio/LEEME.md) describe el editor, el uso de FastSurfer, las etiquetas sin clasificación de tejido y el registro entre sesiones. El archivo de revisión `.eloc` contiene anatomía sensible y debe quedar fuera del repositorio.

En **Resultados → Ver estudio en 3D**, el visor usa exclusivamente los archivos del reporte recién procesado. Las capas disponibles dependen de las series y de los resultados del análisis. **Demo 3D** abre un ejemplo local de ds000114 con una lesión simulada. La reconstrucción es experimental y carece de validación clínica.

El código propio usa la licencia MIT. Las superficies fsaverage6 y la parcelación de Destrieux incorporadas en `app/atlas_datos.js` conservan la [licencia de FreeSurfer](app/FreeSurfer.txt). Para reproducir la conversión desde la plantilla de FreeSurfer 8.2.0, consulta [el generador](herramientas/generar_atlas.py).

<img src="docs/img/app_copiloto.png" width="100%" alt="Copiloto prequirúrgico con el caso, las regiones en riesgo, el orden de la sesión y la potencia estimada de cada paradigma">

En el cuarto de control, la consola corre en una laptop sin internet y proyecta los paradigmas en un monitor
extendido que da al bore; el recuadro se ajusta a esa pantalla. La caja de trigger convierte cada pulso del
resonador en una tecla, y la consola guarda en `events.tsv` los tiempos reales de cada bloque.

<img src="docs/img/app_consola.png" width="100%" alt="Consola de paradigmas con la biblioteca clínica, la línea de tiempo de bloques y el panel de la corrida con los triggers">

Al terminar, el botón "Analizar en el servidor" abre la página de análisis, donde subimos el BOLD de cada corrida,
el T1 3D, la difusión y, si la hay, la máscara de la lesión. El servidor puede ser cualquier Linux de la red del
hospital; pide una clave en cada llamada y no debe quedar expuesto a internet. Cuando acaba, abre el reporte y deja
las series DICOM listas para bajarlas en un zip o mandarlas al PACS.

<img src="docs/img/app_analisis.png" width="100%" alt="Página de análisis con las corridas de la consola a la izquierda y las etapas del pipeline avanzando a la derecha">

El reporte tiene un visor NiiVue en tres planos y 3D con los mapas, los tractos y la lesión, además del bisturí
virtual, la curva de lateralidad, la tabla motora, el reposo, el control de calidad y el método con sus límites. La
serie 9100 es una Secondary Capture a color para cualquier PACS. La 9101 es una MR monocromática de 12 bit con la
activación y los tractos grabados a intensidad máxima, para Brainlab o StealthStation. Las dos comparten el
`FrameOfReferenceUID` del T1.

Con un mapa encendido, la activación va en rojo-amarillo, la escala habitual de FSL, y la barra dice el t del umbral y
el del tope. Con varios, el primero la conserva y cada uno de los demás lleva la suya, para no confundir la mano con el
pie. La lesión es un contorno blanco con filo negro: en rojo se confundiría con la activación.

<img src="docs/img/app_reporte.png" width="100%" alt="Reporte web del voluntario de ds000114 con el visor en tres planos y 3D, la curva de lateralidad, la tabla motora y los tractos">

## Requisitos del sistema

Lo medimos con el caso de demostración completo (dos tareas, T1 y difusión de ds000114) en dos configuraciones. La
máquina de medición es un servidor Linux ARM64 con 20 núcleos (10 Cortex-X925 a 3.9 GHz y 10 Cortex-A725 a 2.8 GHz),
128 GB de RAM, disco NVMe y una GPU NVIDIA. En esa medición sólo `eddy` usó la GPU y corrimos con `SUITE_HILOS=16`. Para el mínimo
fijamos el análisis a 4 de los núcleos lentos con `taskset`, con `SUITE_HILOS=4` y la GPU apagada.

En la planeación con una RM previa, nnU-Net, SynthStrip, HD-BET y FastSurfer comprueban CUDA en sus propios entornos. La variable de servidor `SUITE_DISPOSITIVO` admite `auto` (preferir GPU y volver a CPU si falla la ejecución en CUDA), `cpu` o `cuda` (exigir GPU a las redes). BET, los registros FLIRT y el GLM de AFNI siguen en CPU. La elección de `eddy` para difusión es independiente. En la Mac, **Solapamiento anatómico y fuentes** indica el dispositivo y el tiempo medido en cada análisis.

| | Mínimo | Lo medido |
|---|---|---|
| Sistema | Linux de 64 bits (Ubuntu 22.04 o 24.04), ARM64 o x86-64 | Ubuntu, ARM64, Python 3.12 |
| Procesador | 4 núcleos | con 4 núcleos el caso completo tarda 2 h 26 min |
| Memoria | 8 GB | 4.1 GB en el proceso más grande, igual con 4 que con 16 hilos |
| Disco para el software | 13 GB | FSL 11 GB, AFNI 284 MB y los tres entornos de Python 1.1 GB |
| Disco por estudio | 2 GB | 200 MB en la carpeta del caso y 1.6 GB en la caché |
| GPU | opcional | con una GPU NVIDIA, la etapa de tractos baja de 1 h 36 min a 9 min |

Tiempos por etapa del mismo caso:

| Etapa | 20 núcleos y GPU | 4 núcleos sin GPU | Con caché |
|---|--:|--:|--:|
| Conversión y control de calidad | 1 s | 1 s | 2 s |
| fMRI, generación de verbos (173 volúmenes) | 14 min 38 s | 19 min 52 s | 0 s |
| fMRI, motor (184 volúmenes) | 14 min 20 s | 22 min 31 s | 1 s |
| Parénquima | 1 min 17 s | 2 min 11 s | 10 s |
| Lateralidad (registro al MNI) | 2 min 49 s | 4 min 40 s | 8 s |
| Tractos, con `eddy` | 8 min 59 s | 1 h 35 min 52 s | 0 s |
| Bisturí, DICOM y reporte | 15 s | 24 s | 16 s |
| Total | 42 min 19 s | 2 h 25 min 31 s | 38 s |

En la máquina mínima, dos tercios del tiempo se van en la etapa de tractos, casi todo en `eddy` sobre CPU. Sin GPU, conviene mandar el caso en cuanto
termina el estudio: las dos tareas quedan listas en unos 45 minutos y los tractos llegan después. El caso de
demostración entra como NIfTI, así que la conversión no cuenta el paso por `dcm2niix`. Una corrida de reposo de 152
volúmenes (ds000030) tardó 17 min en preprocesarse con 16 hilos. La consola sólo necesita Chrome o Edge y una salida
de video para el monitor del bore.

## Instalación

Una misma computadora puede hacer de servidor y de consola. En el servidor, primero se instalan [AFNI](https://afni.nimh.nih.gov/pub/dist/doc/htmldoc/background_install/main_toc.html) y
[FSL](https://fsl.fmrib.ox.ac.uk/fsl/docs/install/) con sus instaladores oficiales, y luego:

```bash
sudo apt install dcm2niix tcsh dcmtk
```

Después se clona el repositorio y se crean tres entornos de Python:

```bash
git clone <url-del-repositorio> elocuente && cd elocuente
python3 -m venv ~/venvs/dipy  && ~/venvs/dipy/bin/pip install dipy nibabel numpy scipy
python3 -m venv ~/venvs/hdlab && ~/venvs/hdlab/bin/pip install pydicom pillow nibabel numpy scipy
python3 -m venv ~/venvs/afni  && ~/venvs/afni/bin/pip install nilearn nibabel numpy scipy matplotlib
export SUITE_PYA=~/venvs/afni/bin/python SUITE_AFNI=~/abin SUITE_FSL=~/fsl
```

Si AFNI o FSL quedaron en otra carpeta, se cambian esas variables; la lista completa está en
[docs/REFERENCIA.md](docs/REFERENCIA.md#dependencias). El servidor arranca con:

```bash
python3 pipeline/servidor_analisis.py
```

Escucha en el puerto 8790. La primera vez crea `~/.config/suite_fmri/config.json`, con permisos 600 y la clave que
se escribe una vez en cada navegador. Para probar todo sin paciente, bajamos el voluntario ds000114 de OpenNeuro y
corremos el caso de demostración, que también tiene un botón en la página de análisis:

```bash
aws s3 sync --no-sign-request s3://openneuro.org/ds000114 ~/datos/ds000114 \
  --exclude "*" --include "sub-07/ses-test/*" --include "*.json" --include "*.tsv" --include "dwi.bv*"
bash pipeline/suite_demo.sh
```

La consola queda en `http://<servidor>:8790/app/index.html`. Para sincronizar con el resonador falta armar la
[caja de trigger](#caja-de-trigger).

## Qué hace cada etapa

<img src="docs/img/etapas.png" width="100%" alt="Ocho cortes del mismo voluntario, uno por etapa: T1, tSNR, GLM, recorte al parénquima, ROIs de lenguaje, tractos, bisturí virtual y un cuadro de la serie DICOM 9100">

<sub>Salidas del caso de demostración (ds000114, sujeto 07) en convención radiológica. En el panel 4, lo gris es lo
que quitó el recorte. El panel 8 es un cuadro de la serie DICOM 9100 sin retocar.</sub>

`pipeline/suite.py CASO` lee `CASO/caso.json` y escribe `CASO/estado.json` cada vez que algo cambia; la página de
análisis lo consulta cada segundo. Si una etapa no aplica, se salta y explica por qué: sin tarea de lenguaje no hay
lateralidad, y sin difusión no hay tractos.

| # | Etapa | Herramienta | Qué hace |
|:-:|---|---|---|
| 1 | Conversión | `dcm2niix -ba y` | Pasa DICOM, zip o NIfTI a NIfTI anonimizado con su JSON. Avisa si el TR del DICOM no coincide con el de la consola. |
| 2 | Control de calidad | `qc_bold.py` | Mide el BOLD crudo. Bloquea un reposo sin fluctuaciones fisiológicas. |
| 3 | fMRI por corrida | `tareas/fmri_tareas.py` | GLM de cada tarea en el espacio del T1 del paciente. |
| 3′ | Reposo | `p7_reposo.py` | Preprocesamiento propio y mapas motor y de lenguaje por conectividad de semilla. |
| 4 | Parénquima | FSL `fast` | Máscara de sustancia gris y blanca sobre el T1 que AFNI ya dejó sin cráneo; todos los mapas se recortan a ella. |
| 5 | Lateralidad | FLIRT, FNIRT y `p2_lateralidad.py` | LI del lenguaje en ROIs de Harvard-Oxford llevadas al paciente. |
| 5′ | Segunda vía | FSL FEAT y `p9_fsl.py` | Repite el análisis de cada tarea con otro programa y marca en qué coincide con AFNI. No cambia el mapa oficial. |
| 6 | Tractos | FSL `eddy`, DIPY y `p3_tractos.py` | Corrige corrientes de Foucault y movimiento; CST y arqueado de los dos lados con CSD probabilística. |
| 7 | Bisturí virtual | `p6_bisturi.py` | Distancia de la lesión a cada activación, red y haz. |
| 7′ | Segunda opinión de los tractos | DSI Studio y `p10_dsi.py` | Repite CST y arqueado con otro programa, mide en qué coinciden y agrega las vías cercanas a la lesión. No cambia los tractos oficiales. Opcional. |
| 8 | DICOM | `p4_dicom.py` | Serie a color para PACS y serie de 12 bit para neuronavegación. |
| 9 | Reporte | `p5_reporte.py` | Visor, bisturí, lateralidad, reposo, tractos, calidad y método. |

El GLM, el preprocesamiento del reposo, la segmentación, el registro al MNI y la tractografía son los pasos más
lentos, así que se guardan en `SUITE_CACHE` con un hash de la entrada. Si la misma serie vuelve a llegar, la etapa
reutiliza el resultado y lo indica.

## fMRI de tareas

<img src="docs/img/bold_senal.webp" width="100%" alt="Corte del EPI reproduciéndose volumen a volumen con una cruz en el vóxel del pico; a la derecha su señal se dibuja sobre el modelo de bloques">

<sub>Generación encubierta de verbos en el voluntario de ds000114 (TR 2.5 s). La cruz marca el vóxel que mejor
sigue a la tarea. Su señal, promediada en 27 vóxeles y sin deriva lenta, se dibuja sobre los bloques convolucionados
con la respuesta hemodinámica; r = 0.90.</sub>

Cada corrida pasa por `afni_proc.py` con los bloques `tshift align volreg blur mask scale regress`. Corregimos el
tiempo de corte con el `SliceTiming` del DICOM cuando viene. Philips no lo guarda, así que la página de análisis
pide el orden de cortes y la multibanda del ExamCard (`"orden_cortes"` y `"multibanda"` en `caso.json`) y con eso
arma los tiempos. Si se desconocen, se omite `tshift` y el GLM de tareas incluye la derivada temporal de cada condición
como regresor de ajuste. Se calcula en segundos a partir del diseño AFNI antes de la censura. Los pesos del contraste
principal se mantienen. El reporte explicita que se omitió la corrección del tiempo de corte. El EPI se registra al T1 con costo `lpc+ZZ`,
`-giant_move` y `-check_flip`; este último detecta si el EPI quedó volteado de izquierda a derecha respecto al T1.
La corrección de movimiento toma como referencia el volumen con menos atípicos y se concatena con el registro, de
modo que hay una sola interpolación, a 2 mm. Luego suavizamos a 4 mm FWHM, enmascaramos con la intersección de EPI
y T1 y escalamos a porcentaje de cambio de señal.

Cada condición se modela como un bloque (`BLOCK(duración,1)`, o `dmBLOCK` si las duraciones varían) convolucionado
con la respuesta hemodinámica, junto con 6 parámetros de movimiento por corrida y la deriva lenta. Estimamos con
REML y ruido ARMA(1,1) en `3dREMLfit` y censuramos los volúmenes con más de 0.3 mm de movimiento o más de 5 % de
vóxeles atípicos. Si la corrida tiene un control activo, como palabras contra símbolos, el contraste es la tarea
menos el control. Si no lo tiene, cada condición se compara con el reposo; así sale el mapa motor habitual, con la
somatotopía de dedos, pie y labios.

El umbral es el t crítico para p < 0.001 bilateral según los grados de libertad del modelo, con un clúster mínimo
de 160 mm³. Del modelo sale un semáforo por corrida (`calidad_modelo` en `tareas/fmri_tareas.py`): rojo si se
censuró más de 30 %, quedan menos de 40 grados de libertad, el movimiento correlaciona con la tarea a más de 0.5 o
`-check_flip` sospecha un volteo; ámbar a partir de 20 %, 60 grados de libertad, r 0.3 o vóxeles con el tope de 4095.
Ninguna guía fija estos números; son criterio del centro. Cada corrida guarda además si el paciente se entrenó y si
hizo la tarea, como piden la ACR, la OHBM y el dictado de la ASFNR; si no se registró, el reporte lo dice.

Después multiplicamos el mapa por la máscara de sustancia gris y blanca de FAST para quitar venas piales y
LCR de los surcos, y el reporte dice cuánto se quitó. Junto a la lesión no usamos FAST, porque clasifica el edema y
el tumor como LCR o fondo y borraría la corteza perilesional: dentro de la lesión y a 15 mm de su borde la máscara es
el cerebro entero, y ningún clúster que toque esa zona se quita por tamaño. De cada mapa reportamos el pico, el volumen sobre el umbral,
el LI y la distancia del pico al haz que le corresponde: el arqueado del hemisferio dominante para lenguaje y el CST
del lado del pico para mano y pie. La cara va por la vía corticobulbar, que no se reconstruye.

<img src="docs/img/bold_pasos.png" width="100%" alt="Cuatro paneles del mismo corte: EPI alineado al T1, mapa de tSNR, t de verbos sin umbral y mapa final con umbral">

<p>
<img src="docs/img/superficie.jpg" width="49.5%" alt="Corteza izquierda con los mapas de verbos, dedos, pie y labios">
<img src="docs/img/somatotopia.jpg" width="49.5%" alt="Vista superior con el pie medial y la mano y los labios laterales sobre el giro precentral">
</p>

<sub>Los cuatro mapas del voluntario sobre su propia corteza, con verbos en ámbar y dedos, pie y labios en tonos
fríos, del pie (medial) a los labios (lateral) en el giro precentral. El color se desvanece cerca del umbral en
lugar de cortarse (umbral transparente, Allen 2012).</sub>

## Reposo

<img src="docs/img/reposo.jpg" width="100%" alt="Redes motora y de lenguaje en reposo sobre corteza de vidrio, con las seis semillas en ámbar">

<sub>Reposo de otro voluntario público (ds000030, 152 volúmenes, TR 2 s). Quedaron 129 volúmenes útiles y 105
grados de libertad, y la conectividad entre las dos manos fue r = 0.75. La red motora va en turquesa, la de
lenguaje en ámbar, y los puntos son las seis semillas.</sub>

Una corrida marcada como reposo pasa primero por el control de calidad. Si es apta, `p7_reposo.py preproc` la
preprocesa con AFNI en el espacio del paciente (`despike tshift align volreg blur mask scale regress`). Regresamos
12 parámetros de movimiento con sus derivadas, la señal de la sustancia blanca erosionada y tres componentes
principales del LCR erosionado, censuramos a 0.2 mm o 5 % de atípicos y aplicamos un pasa altas de 0.01 Hz en el
mismo paso (`3dTproject`). No usamos pasa bajas porque en una corrida clínica de 150 a 250 volúmenes el pasabanda de
0.01 a 0.1 Hz deja muy pocos grados de libertad.

Las semillas son esferas de 6 mm definidas en MNI y llevadas al T1 con la inversa de FNIRT. Para motor usamos el
"knob" de la mano de los dos lados. Para lenguaje, el giro frontal inferior y el temporal superior posterior de los
dos lados, con el mismo peso, para que la red no arranque cargada hacia un hemisferio. La serie de cada red es el
promedio de sus semillas, y el mapa es la r de Pearson vóxel a vóxel sobre los volúmenes no censurados, convertida a
z = atanh(r)·√(gl − 3). Como dos series lentas se parecen por azar más que dos series blancas, los grados de libertad
son el menor entre los que deja la regresión y el número efectivo de muestras de Bartlett,
N / (1 + 2 Σ ρ<sub>semilla</sub>(k) ρ<sub>vóxel</sub>(k)). El umbral es el mismo de la tarea (z > 3.29, p < 0.001).

El LI en reposo se calcula con bootstrap ponderado por umbral, dejando fuera 10 mm alrededor de cada semilla para
que su autocorrelación local no infle su lado. Si la conectividad entre las dos manos no pasa de r = 0.4, la etapa
lo avisa. Los mapas de reposo entran como capas propias en el visor, el bisturí y las series DICOM, pero no se usan
para medir la distancia del pico al haz, porque el pico de un mapa de semilla es la semilla misma. Cuando no hay
tarea de lenguaje, la lateralidad informa el LI en reposo, pero sólo como orientación y sin ocupar el lugar de la
tarea.

## Lateralidad del lenguaje

Registramos al MNI152 el T1 sin cráneo que deja AFNI, con FSL (FLIRT de 12 grados y FNIRT), y guardamos la inversa. Se calcula una vez
por T1 y la comparten la lateralidad y el reposo. Si el caso trae la máscara de la lesión, la lesión dilatada 4 mm
sale de la función de costo (`-inweight` en FLIRT, `--inmask` en FNIRT; Brett 2001), para que el tumor no deforme el
atlas a su alrededor, y ese registro se guarda aparte. Las ROIs salen de Harvard-Oxford (probabilidad máxima, umbral de
25 %), se parten en izquierda y derecha por la x de MNI y se llevan al paciente. La frontal incluye la pars
opercularis y la pars triangularis; la temporoparietal, el temporal superior y el medio posteriores, el
supramarginal y el angular.

El LI es (I − D) / (I + D). Lo calculamos con bootstrap ponderado por umbral (Wilke y Lidzba 2007) y, para
comparar, contando vóxeles al umbral del reporte. Arriba de 0.2 es izquierdo, abajo de −0.2 es derecho y en medio
es bilateral. El reporte dibuja la curva del LI contra el umbral para ver si la dominancia se sostiene al mover el
corte. Si ningún vóxel de la región pasa el umbral, el lado es "no evaluable": el bootstrap da un número, pero sale
de señal subumbral. Si el conteo y el bootstrap no caen en la misma categoría, el resultado lleva un aviso.

También calculamos el LI por vía (Hickok y Poeppel 2007, Saur 2008). La dorsal reúne la pars opercularis, el
precentral ventral, el temporal superior posterior, el planum temporale, el opérculo parietal y el supramarginal. La
ventral reúne la pars triangularis, la orbitaria lateral, el polo temporal, el temporal superior anterior, el
temporal medio, el temporal inferior y el fusiforme temporal posterior (área de lenguaje temporal basal). El
fusiforme temporooccipital queda fuera porque con estímulos escritos se activa por lectura.

Una tercera medida no usa umbral: la media del porcentaje de cambio positivo en cada ROI y su homóloga, con el
coeficiente de la misma tarea. Es la comparación de magnitudes que recomiendan en el foro de AFNI y sirve de control
cuando el LI cambia mucho al mover el umbral. El reporte muestra las tres medidas para las dos ROIs, el global y las
dos vías.

## Tractografía

<img src="docs/img/tractos.jpg" width="100%" alt="Tracto corticoespinal y fascículo arqueado de los dos lados, coloreados por dirección">

<sub>CST y arqueado de los dos lados en el voluntario de ds000114, coloreados por dirección.</sub>

Antes de todo, FSL `eddy` corrige las corrientes de Foucault y el movimiento entre volúmenes, reemplaza los cortes con
caída de señal (`--repol`) y rota los bvecs. Con una GPU NVIDIA usa `eddy_cuda`, que en el caso de demostración tardó
7 minutos; sin GPU usa `eddy_cpu`. Si el estudio trae un b0 con la fase invertida (`"b0_inverso"` en `caso.json`),
`topup` estima el campo de susceptibilidad y `eddy` lo aplica. Con `median_otsu` sacamos la máscara y ajustamos el
tensor; la FA sirve para registrar y como criterio de parada. La
FA se registra a FMRIB58 con FNIRT, y con la inversa el atlas JHU de tractos cae en el espacio de la difusión. El
modelo es CSD (Tournier 2007) con respuesta automática; en datos multicapa se elige la capa con `--shell`. El
seguimiento es probabilístico, sembrado dentro de cada tracto del atlas donde la probabilidad pasa de 25 %. Sólo se
quedan las fibras que no salen de su territorio y tocan los dos extremos: el CST va de tronco a corteza y el
arqueado de frontal a temporal. También se descartan las que pasan más de 4 mm al otro hemisferio (la línea media
sale del MNI llevado a la difusión); en el CST el filtro sólo actúa por encima del bulbo, para no cortar la
decusación. Sin él, unas cuantas fibras del arqueado derecho cruzaban por el cuerpo calloso y el bisturí las contaba
como contacto con una lesión izquierda. Del CST también salen las fibras que recorren más de 5 mm dentro del cerebelo
(atlas estructural MNI, probabilidad mayor de 50 %): en el puente el seguimiento pasaba al pedúnculo cerebeloso medio.
En el voluntario de ds000114 eran 320 de 1090 a la izquierda y 123 de 1505 a la derecha. Al final, un registro rígido
de b0 a T1 por información mutua deja las fibras en milímetros del T1 (`.tck`), con un mapa de densidad por haz.

## Bisturí virtual

<img src="docs/img/bisturi.jpg" width="100%" alt="Lesión simulada roja vista por una ventana en la corteza, con márgenes de 5 y 10 mm, el mapa de la mano y el CST izquierdo">

<sub>Lesión simulada de 2.1 mL en el voluntario de ds000114, vista por una ventana en la corteza, con márgenes de
5 mm (rojo) y 10 mm (ámbar). Está a 2.4 mm del mapa de dedos (riesgo alto) y a 7.8 mm del CST izquierdo
(intermedio), medidos de borde a borde.</sub>

La lesión es una máscara NIfTI dibujada sobre el T1 del mismo estudio, con ITK-SNAP o 3D Slicer, que se sube en el
campo "Lesión" y se lleva a la rejilla del T1 por coordenadas de mundo. Si no hay una dibujada, `"lesion": "auto"`
con un `"flair"` en `caso.json` hace un borrador (`p8_lesion.py`): el FLAIR se lleva al T1 con FLIRT rígido sin
búsqueda, se normaliza con la mediana del hemisferio sano y se toma la mayor región con z ≥ 2, cerrada y rellena.
Sirve para gliomas y edema, no para cavidades con LCR, y el reporte lo marca como borrador. Contra ella medimos cada mapa de tarea y de
reposo sobre el umbral dentro del parénquima y cada haz reconstruido; del haz cuenta todo vóxel con al menos una
fibra, que es el criterio conservador. Para cada estructura calculamos la distancia mínima de borde a borde con una
transformada de distancia euclidiana en milímetros que respeta el tamaño del vóxel, además del volumen que cae
dentro de la lesión y el par de puntos más cercanos. A menos de 5 mm el riesgo es alto, de 5 a 10 mm es intermedio y
a más de 10 mm es bajo. Estas distancias son aproximadas: dependen del registro EPI–T1, de la distorsión y del
suavizado, y el reporte lo advierte como pide la OHBM (Voets 2025).

Las superficies llegan al visor submuestreadas a 2 mm, y la cruz del visor hace de punta del bisturí: mide la
distancia a cada estructura con un error de alrededor de 1 mm. Un clic en una fila de la tabla salta al punto más
cercano, y el margen de resección, de 0 a 20 mm, muestra qué se alcanzaría. En las series DICOM, el contorno de la
lesión va en rojo, sólo en la de color.

## Control de calidad

Antes de procesar, `qc_bold.py` mide sobre el NIfTI crudo el tSNR, la autocorrelación a un TR, la correlación entre
vóxeles vecinos y la fracción de potencia entre 0.01 y 0.1 Hz. Un reposo con autocorrelación o correlación entre
vecinos menor de 0.10 se bloquea, porque con él un mapa de semilla dibujaría ruido con forma de cerebro. En una
tarea este filtro no decide, porque un GLM de bloques da resultado aun con ruido blanco. Ahí cuentan la potencia del
diseño, que calcula el copiloto, y el control de calidad de AFNI: movimiento, censura y Dice entre EPI y T1.

El mismo paso revisa la entrada corte por corte: un volumen con algún corte por debajo del 30 % de su mediana en el
tiempo se marca como vacío o cortado, y un BOLD en enteros con intensidad media menor de 1000 lleva aviso, porque el
redondeo pesa como ruido. `AFNI_LEFT_IS_LEFT` se fija en NO al correr AFNI, sin importar el `.afnirc` de la
máquina.

## Zonas ciegas, robustez y cumplimiento

Tres capas ayudan a leer el mapa sin cambiarlo.

**Zonas ciegas** (`zonas_ciegas.py`). Marca dónde el BOLD no puede mostrar nada: sin señal (cerebro del T1 fuera de
la máscara del EPI), caída por susceptibilidad (EPI base por debajo del 40 % de la mediana), tSNR bajo (por debajo
del 40 % de la mediana) y cavidad (LCR de FAST dentro de la lesión). Cuenta el parénquima y, junto a la lesión, el
cerebro entero a 15 mm; descarta grupos menores de 0.1 mL. En el visor va rayada encima del mapa, y la cruz dice la
causa. El reporte da el porcentaje ciego de cada ROI de lenguaje y de los 10 mm alrededor de la lesión. Lo piden la
OHBM y el dictado de la ASFNR. Los umbrales son criterio del centro.

**Robustez** (`robustez.py`). Rehace la parte final del análisis con seis variantes: suavizado de 0, 4 y 6 mm,
censura de 0.3 y 0.5 mm o ninguna, y la derivada temporal de cada regresor para respuestas retrasadas. Reutiliza el
registro de la corrida oficial y copia el modelo de su `proc.afni`, así que sirve para cualquier diseño; tarda
minuto y medio por corrida. Cada variante se umbraliza con sus propios grados de libertad. La capa del visor dice en
cuántas variantes aparece cada vóxel, y la tabla da el volumen y el LI por conteo de cada una. La OHBM pide comparar
el mapa con y sin cada corrección porque la censura y la regresión cambian los falsos negativos.

**Segunda vía con FSL** (`p9_fsl.py`). FEAT repite el análisis de cada corrida de tarea desde el BOLD original, con los
mismos volúmenes descartados y censurados, el mismo suavizado, los mismos contrastes y el mismo umbral que AFNI. Lo
demás es propio de FSL: MCFLIRT, FILM y registro BBR al T1. El reporte pinta tres colores (ambos, sólo AFNI, sólo FSL),
da los mililitros de cada uno, enlista los clústeres que ve un solo programa con su distancia a la lesión y compara la
lateralidad de los dos. El mapa oficial, el bisturí y el DICOM siguen saliendo de AFNI. No nos quedamos sólo con la
coincidencia, porque eso borraría posible función junto a la lesión, y tampoco ponderamos los programas, porque
no tenemos con qué justificar un peso. Si los dos registros al T1 difieren más de 4 mm en promedio, la corrida no se
compara; ese límite es criterio nuestro. En los dos casos con que la probamos la etapa tardó 2 y 6 minutos. Las corridas con fase invertida todavía no pasan por FEAT. Los dos programas
parten de los mismos datos: que coincidan habla del procesamiento, no demuestra función. Se apaga con
`"segunda_via": false` en `caso.json`.

**Segunda opinión de los tractos con DSI Studio** (`p10_dsi.py`). AutoTrack parte de la misma difusión, ya corregida por
`eddy`, y sigue el corticoespinal y el arqueado de los dos lados. Si hay lesión, agrega las vías que en el atlas de DSI
Studio pasan a 20 mm o menos de ella, entre longitudinal superior II y III, frontal oblicuo, frontooccipital inferior,
uncinado, radiación óptica y cíngulo; sin lesión, agrega frontal oblicuo, frontooccipital y radiación óptica. El reporte
da la distancia de cada vía a la lesión junto a la de Elocuente, qué parte de cada haz tiene fibras del otro programa a
4 mm o menos y dónde está lo que sólo dibuja uno. En el visor es una capa que abre apagada. Los tractos oficiales, el
bisturí, las distancias y el DICOM no la usan. Los límites de 20 y 4 mm son criterio nuestro. La hemos corrido con un solo voluntario
sano: ahí señaló que nuestro corticoespinal izquierdo mandaba una rama de 3.3 mL al cerebelo, y con eso agregamos el
filtro del cerebelo. No hay validación contra estimulación cortical ni subcortical. Las 14 vías tardaron 4 minutos y medio, y
menos de uno cuando ya estaban en caché.

DSI Studio no viene con Elocuente. Corre aparte, en un contenedor de Docker sin red, y su licencia (CC BY-NC-SA 4.0)
no permite uso comercial. Si no está instalado, la etapa se omite y lo demás sale igual. Se apaga con
`"segunda_tractos": false` en `caso.json`; la carpeta y la imagen se cambian con las variables de
[docs/REFERENCIA.md](docs/REFERENCIA.md).

**Cada movimiento contra los otros** (`entre_movimientos.py`). Cuando una corrida trae dos o más movimientos y no tiene
bloques de control, el reporte agrega una segunda lectura: la mano contra el pie y los labios, y así con cada uno. El
mapa oficial sigue siendo el movimiento contra el reposo, y el bisturí, las distancias y el DICOM no usan esta capa. Se
calcula con lo que dejó 3dREMLfit (coeficientes, matriz y ruido de cada vóxel), sin repetir el análisis. Con la misma
fórmula se rehacen los mapas contra el reposo; si no salen iguales a los de AFNI, la capa no se publica y el reporte lo
dice. Sólo marca donde el propio movimiento activa más que el reposo (t ≥ 2), para que una zona que el pie desactiva no
parezca de la mano. En el visor viene apagada; al encenderla, el mapa oficial queda atenuado debajo. Una zona que no
sale aquí puede servir a varios movimientos y no se descarta. Se apaga con `"entre_movimientos": false`.

**Hoja de cumplimiento** (`cumplimiento.py`). Evalúa 36 exigencias de ACR, OHBM, ASFNR, dictado ASFNR, AAN, ESNR y
COBIDAS (detalle en `docs/investigacion_bold/NORMAS_BOLD.md`). Cada una queda como cumple, no cumple, dispensada,
no aplica o sin dato. Ninguna detiene el análisis; lo que no se hizo a propósito se dispensa con un motivo en
`caso.json` (`"dispensas": {"R12": "el protocolo del Ingenia no trae fase invertida"}`).

**Reporte estructurado** (`estructurado.py`). Borrador con el orden del dictado de la ASFNR: indicación, técnica,
calidad, hallazgos, lateralidad, robustez, tractografía, zonas ciegas, limitaciones e impresión. Los giros salen de
Harvard-Oxford llevado al paciente (`atlas_sujeto.py`, con el hemisferio decidido en MNI). Las limitaciones se
escriben solas a partir de lo que faltó o salió dudoso. Se copia o se descarga desde el reporte; lo firma el
neurorradiólogo.

## Opciones de adquisición y ruido

- **Distorsión:** con 3 a 5 dinámicas de fase invertida (`"bold_inverso"` en `caso.json`, o el campo "BOLD con fase
  invertida" de la página) AFNI corrige la distorsión con el bloque `blip` (3dQwarp `-plusminus`). Todavía no lo
  probamos con datos del Ingenia.
- **RETROICOR:** con el SCANPHYSLOG de Philips (`corridas[i].physlog`), `retroicor.py` toma pulso y respiración, se
  alinea con la marca de fin de barrido (0x0020) y añade 8 regresores por volumen al GLM. Sin orden de cortes no se
  pueden hacer por corte. Probado sólo con un registro sintético.
- **MP-PCA:** `"mppca": true` quita ruido térmico del BOLD crudo antes de AFNI (DIPY, parches de 5×5×5). En POSTOP01
  (3 T, 3.6 mm, 32 canales) no cambió el tSNR, porque ahí domina el ruido fisiológico; por eso viene apagado.

## Control de calidad del centro

`fbirn_qa.py` mide una serie del fantoma de gel con el protocolo fBIRN (Friedman y Glover 2006): SFNR, SNR,
fluctuación, deriva, radio de decorrelación de Weisskoff y fantasma N/2, y lo añade al historial del equipo.
`tablero_fantoma.py` dibuja las tendencias por equipo con una banda de referencia (media ± 2 DE de las primeras
mediciones) y marca lo que sale de ella o pasa los límites del centro (deriva 1 %, fluctuación 0.2 %).

```bash
python pipeline/fbirn_qa.py --serie fantoma.nii.gz --equipo "Ingenia 3T"
```

```bash
python pipeline/tablero_fantoma.py
```

MRIQC por caso (después de la suite, porque usa su carpeta `bids`):

```bash
python pipeline/mriqc_caso.py ~/casos/<caso>/elocuente
```

En la Spark necesita ANTs 2.6.5 (`~/opt/ants-2.6.5`, compilado desde el código fuente) y la carpeta `~/opt/mriqc_fs`;
el script arma ese entorno solo.

Al terminar, MRIQC incorpora sus métricas al reporte existente del caso. Si se vuelve a generar el reporte,
`p5_reporte.py` también recoge la carpeta `mriqc` junto a `para_reporte.json` (o la indicada con `--mriqc`).
La sección «Calidad de imagen · MRIQC» muestra cada corrida con la versión, unidades, definición y campo JSON
de origen de cada medida; incluye enlaces a las copias de métricas y al HTML de MRIQC cuando existe.
El tSNR corresponde al procesamiento propio de MRIQC, y el porcentaje de FD conserva el umbral documentado por
esa ejecución. Los datos ausentes se indican como no disponibles, sin asignarles un estado de calidad.
La suite conserva sus medidas de AFNI por separado. MRIQC sigue siendo un paso explícito después del análisis.

## Comparación con FSL

<img src="docs/img/validacion.png" width="100%" alt="Seis cortes axiales con la coincidencia entre Elocuente y FSL: verbos, dedos, pie y labios contra FEAT, y las redes motora y de lenguaje en reposo contra MELODIC, con las semillas marcadas">

<sub>Ámbar donde coinciden, turquesa lo que sólo marcó Elocuente y blanco lo que sólo marcó FSL. Paneles 1 a 4:
ds000114 contra FEAT, a p < 0.001 con clúster mínimo de 160 mm³. Paneles 5 y 6: ds000030, la red de semilla a
z > 3.29 contra el componente de MELODIC a z > 3.</sub>

Corrimos FSL FEAT sobre las dos tareas del voluntario de ds000114 con un preprocesamiento lo más parecido posible al
de la suite: el mismo volumen inicial descartado, corrección de tiempo de corte, MCFLIRT, suavizado de 4 mm, los 6
parámetros de movimiento como regresores y registro BBR al T1. Los dos paquetes siguen difiriendo en la HRF, el filtro
temporal y el modelo de ruido, así que no esperábamos mapas idénticos. Umbralamos los dos a p < 0.001 bilateral y los
comparamos en la misma rejilla de 2 mm.

| Mapa | Dice | r espacial | Distancia entre picos | Volumen Elocuente / FEAT |
|---|--:|--:|--:|--:|
| Verbos | 0.67 | 0.78 | 4.5 mm | 224 / 194 mL |
| Dedos | 0.47 | 0.80 | 5.7 mm | 35 / 13 mL |
| Pie | 0.50 | 0.71 | 2.8 mm | 17 / 10 mL |
| Labios | 0.52 | 0.76 | 6.3 mm | 22 / 14 mL |

Los picos quedan a 6.3 mm o menos, unos tres vóxeles, y los dos programas dan lenguaje izquierdo (LI por bootstrap de
0.58 con Elocuente y 0.63 con FEAT). En las tareas motoras FEAT es más conservador: sus mapas miden entre un tercio y
dos tercios de los nuestros, y del 67 al 86 % de lo que marca FEAT también lo marca Elocuente. La diferencia está en el
borde de los clústeres, que es lo que mueve la distancia a la lesión; por eso el reporte deja escrito el umbral de
cada mapa.

Para el reposo usamos MELODIC, que separa la señal en componentes independientes sin semillas. Preprocesamos el BOLD
de ds000030 sólo con FSL (MCFLIRT, BET, 4 mm y pasa altas de 100 s), MELODIC eligió 41 componentes y para cada red
buscamos el que más se le parece. La red motora coincide bien: r = 0.72, Dice 0.71, y las dos semillas de la mano caen
dentro del componente. La de lenguaje coincide menos (r = 0.54, Dice 0.41); el componente más parecido se carga hacia
los temporales y deja fuera las semillas frontales. Ésa es la razón de que el LI en reposo salga sólo como orientación.

Las dos comparaciones se repiten con `validacion/feat_vs_afni.py` y `validacion/melodic_vs_semillas.py`.

**¿Sale el mismo mapa otro día?** `validacion/repetibilidad.py` compara dos sesiones de la misma persona ya procesadas por la
suite, y `validacion/repetibilidad_grupo.py` junta a varias. Con los 10 voluntarios de ds000114 (1.5 T, dos sesiones), el
Dice mediano en la región de cada tarea fue 0.44 con los dedos, 0.54 con el pie, 0.47 con los labios y 0.58 con verbos, y
la lateralidad de las dos regiones de lenguaje juntas quedó del mismo lado en 9 de 10. `validacion/contraste_motor.py` mide
lo mismo para la capa de cada movimiento contra los otros: se repitió mejor que contra el reposo en 6 de 10 con los dedos,
10 de 10 con el pie y 4 de 10 con los labios. Es una medida de repetibilidad, no de exactitud.

## Caja de trigger

<img src="docs/img/caja_pulso.webp" width="100%" alt="Animación de un pulso de luz que entra por el cable coaxial y el BNC, cruza el optoacoplador H11L1, llega a la Raspberry Pi Pico, enciende el LED del frente y sale por el USB">

<sub>Un TR en bucle (2.5 s). El pulso TTL del resonador entra por el BNC, cruza el H11L1, la Pico lo lee, enciende el
LED y lo manda por USB como una tecla.</sub>

En el Philips, en la página din/angio, hay que poner "dispositivo ext. sincr." en Sí, "inicio en din." en 1 e
"intervalo (din.)" en 1 (IFU Ingenia Ambition R12.1, p. 950). El pulso TTL del resonador (4 V, 5 µs) entra por un
optoacoplador H11L1 a una Raspberry Pi Pico, que lo pasa a la consola como tecla USB o por puerto serie. El
optoacoplador deja al resonador eléctricamente aislado de la computadora. La consola marca cada pulso que llega y su
desviación en milisegundos. El esquema, la lista de piezas y el firmware están en
[`caja_trigger/`](caja_trigger/LEEME.md), con un generador de pulsos para ensayar sin resonador.

<img src="docs/img/caja.jpg" width="100%" alt="Modelo de la caja de trigger abierta en vista explotada: BNC aislado, placa perforada con el H11L1, resistencias y diodo de protección, Raspberry Pi Pico, LED y botón de prueba">

## Referencias

- Allen EA, Erhardt EB, Calhoun VD. Data visualization in the neurosciences: overcoming the curse of dimensionality. *Neuron* 2012.
- Biswal B, et al. Functional connectivity in the motor cortex of resting human brain using echo-planar MRI. *Magn Reson Med* 1995.
- Black DF, et al. ASFNR-recommended fMRI paradigm algorithms for presurgical language assessment. *AJNR* 2017.
- Brett M, et al. Spatial normalization of brain images with focal lesions using cost function masking. *NeuroImage* 2001.
- Cox RW. AFNI: software for analysis and visualization of functional magnetic resonance neuroimages. *Comput Biomed Res* 1996.
- Garyfallidis E, et al. DIPY, a library for the analysis of diffusion MRI data. *Front Neuroinform* 2014.
- Hickok G, Poeppel D. The cortical organization of speech processing. *Nat Rev Neurosci* 2007.
- Jenkinson M, et al. FSL. *NeuroImage* 2012.
- Jo HJ, et al. Mapping sources of correlation in resting state FMRI, with artifact detection and removal. *NeuroImage* 2010.
- Ades-Aron B, et al. Improved task-based functional MRI language mapping in patients with brain tumors through Marchenko-Pastur principal component analysis denoising. *Radiology* 2021.
- Friedman L, Glover GH. Report on a multicenter fMRI quality assurance protocol. *J Magn Reson Imaging* 2006.
- Glover GH, Li TQ, Ress D. Image-based method for retrospective correction of physiological motion effects in fMRI: RETROICOR. *Magn Reson Med* 2000.
- Saur D, et al. Ventral and dorsal pathways for language. *PNAS* 2008.
- Tournier JD, et al. Robust determination of the fibre orientation distribution in diffusion MRI. *NeuroImage* 2007.
- Voets NL, et al. Consensus recommendations for clinical fMRI applied to language mapping. *Aperture Neuro* 2025.
- Wilke M, Lidzba K. LI-tool: a new toolbox to assess lateralization in functional MR-data. *J Neurosci Methods* 2007.
- NiiVue, visor web de neuroimagen: github.com/niivue/niivue

<p align="center"><img src="marca/marca_oscuro.svg" width="40" alt="Logo de Elocuente"><br><sub>Elocuente, de RadCortex. Código abierto con licencia MIT. No es un dispositivo médico certificado.</sub></p>
