# Elocuente para Mac y Windows

La versión 0.15.1 cambia el ejemplo 3D: el corticoespinal ya no manda ramas al cerebelo, igual que en los análisis nuevos. La 0.15.0 agregó una segunda opinión de los tractos con DSI Studio: en el reporte repite el corticoespinal y el arqueado, dice en qué coinciden los dos programas y agrega las vías que pasan cerca de la lesión, en una capa aparte. También corrige el visor del reporte: al apagar un tracto seguía dibujado si quedaba otro encendido. La 0.14.0 quitó la barra de abajo: Elo tiene su rincón en una columna, con el paso que sigue, su botón y un alambre que se llena conforme avanzas, y el centro usa toda la altura. Resultados dice en una lista qué falta para analizar. La 0.13.1 rehízo la charla con [Elo](#elo-el-ayudante): platica, sigue el hilo y habla con más expresión. La 0.13.0 se [actualiza con un botón](#actualizar). La 0.12.0 le dio voz a Elo. La 0.11.0 lo trajo: dice qué sigue, contesta dudas y te lleva al botón que buscas, y conecta sola la Spark también desde Windows. La 0.10.0 cambió el diseño: tres secciones (**Planear**, **Sesión** y **Resultados**), una barra abajo que dice qué sigue y un color para cada tipo de tarea. Abre en oscuro y el modo claro está en **Ajustes**. La 0.9.2 mide el TR con los triggers durante la corrida y ajusta las dinámicas. La 0.9.1 lee las ExamCards de Philips. La 0.9.0 pasa la rutina completa de **Planear** a **Sesión**, incluye en ella tus propios paradigmas y toma los tiempos de tu resonador de un estudio tuyo. Las anteriores añadieron la revisión antes del paciente, el desempeño en vivo de las tareas con botones, la comparación de triggers con dinámicas y la posibilidad de preparar el BOLD a partir de una RM previa. La reconstrucción de un estudio propio y el postproceso usan la Spark vinculada. Puedes probar **Demo 3D**, marcar puntos en el atlas, editar paradigmas y presentar estímulos sin conexión.

## Instalación

1. En el menú Apple, abre [Acerca de esta Mac](https://support.apple.com/es-mx/116943). El paquete requiere macOS 13 o posterior. Elige `Elocuente-Apple-Silicon.zip` si aparece «Chip Apple M…» o `Elocuente-Intel.zip` si aparece un procesador Intel.
2. Copia el ZIP a la Mac y ábrelo en Finder. Arrastra **Elocuente.app** a **Aplicaciones**. Ábrela desde allí y, si quieres, consérvala en el Dock.
3. Esta compilación tiene firma local y carece de notarización de Apple. Si macOS indica que desconoce al desarrollador, comprueba el origen y la suma SHA-256 del ZIP. Para una copia de confianza, sigue la [guía de Apple](https://support.apple.com/es-mx/guide/mac-help/mh40616/mac). Si se informa de daños o de software malicioso, detén la instalación.

Para verificar la aplicación descomprimida en la Mac puedes ejecutar en Terminal `codesign --verify --deep --strict --verbose=2 /Applications/Elocuente.app`. Si falla, usa la consola web para el ensayo.

En Windows, descomprime `Elocuente-Windows.zip` completo en una carpeta propia y abre **Elocuente.exe**. `Elocuente-Windows-ARM.zip` es sólo para equipos con procesador Snapdragon. El paquete no lleva firma de editor, así que Windows mostrará un aviso la primera vez: comprueba la suma SHA-256 y elige **Más información → Ejecutar de todas formas**. Si esa PC ya está [vinculada con la Spark](#vincular-un-equipo), se conecta sola al abrir, igual que la Mac. Si no lo está, usa la dirección y la clave del servidor.

## Primer ensayo con proyector

1. Conecta el proyector por cable. En [Configuración del Sistema → Pantallas](https://support.apple.com/es-mx/guide/mac-help/mh40768/mac), elige el proyector y extiende el escritorio. Deja la consola en la Mac.
2. Selecciona **Prueba de proyector · 30 s**. Elige el monitor de destino y pulsa **Proyectar**. Si sólo ves un monitor, prueba **Abrir en ventana**, arrastra esa ventana al proyector y pulsa **Pantalla completa**.
3. Revisa la **Cuadrícula de alineación** en Ajustes. Desactívala antes de iniciar. Para la orientación, pulsa **Ajustar con el paciente** y elige cómo ve la F.
4. Cuando aparezcan las instrucciones, pulsa **Espacio** con la consola o la ventana del paciente activa. Sólo se ignora mientras escribes en un campo de texto. La pantalla alterna entre cruz, mano derecha, cruz, mano izquierda y cruz. Cada bloque dura seis segundos. Para practicar con palabras elige **Verbos en silencio · 30 s**.
5. **Esc** sale de pantalla completa. **Detener** interrumpe la corrida en la consola. Antes de cerrar, guarda los archivos que necesites desde **Archivos de la corrida**.
6. Para practicar, elige en **Ajustes** TR de 2 s e inicio con el primer trigger, vuelve a la sesión, marca **Practicar sin resonador** y pulsa **Preparar**. En el ensayo de proyector se esperan 15 pulsos, uno cada 2 s dentro de los 30 s. Quita la marca al terminar. Los ajustes se conservan entre sesiones.

La simulación sirve para comprobar el funcionamiento de la app. La latencia del proyector, las respuestas y los pulsos del equipo requieren medición en el montaje real. Las dos pruebas de 30 s son para ensayo fuera del resonador.

Al pulsar **Preparar** con inicio por trigger, la tarea arranca sola con el primer pulso del resonador. Si el pulso no llega, **Espacio** la inicia en ese momento y queda registrado como `manual_espacio`. Los pulsos que lleguen después se siguen anotando. Con inicio manual, el tiempo cero depende de tu mano: para el análisis es mejor el trigger.

La conexión de la Cedrus Lumina está en [docs/LUMINA.md](../docs/LUMINA.md).

## Antes de empezar y durante la corrida

El rincón de Elo, al pie de la columna derecha, dice qué sigue y tiene un solo botón para hacerlo: abrir la pantalla, mostrar la F, probar botones y trigger, confirmar la secuencia y preparar. **Antes de empezar** reúne lo mismo en una lista, por si prefieres otro orden: pantalla, orientación, botones, trigger, secuencia, audio y código del participante. Lo que se puede comprobar se comprueba; lo demás lo confirmas tú. Si cambias de participante se vuelven a pedir la orientación y los botones, y si cambias el TR o la botonera, el trigger. La revisión no bloquea la corrida: queda guardada en `corrida.json` tal como estaba al iniciar.

En las tareas que piden botones aparece una marca por ensayo, los aciertos, los que quedaron sin contestar y la mediana del tiempo de respuesta. Hay un aviso si el paciente deja de contestar tres seguidos, si pulsa siempre el mismo botón o si acierta casi al azar. Son reglas simples para orientar al operador, sin validación clínica. El tiempo de respuesta incluye el retraso del proyector y de la botonera.

La única tarea de la biblioteca con respuestas calificadas es **Decisión de rima**. El par «COCHE · LECHE» no se califica porque sólo comparte la terminación. En tus paradigmas, marca **El paciente contesta con un botón** en una lista y elige el botón correcto de cada elemento. En tareas motoras o en silencio la app no puede saber si el paciente las hizo.

Con tres triggers seguidos la consola mide el TR. Si no es el de Ajustes, cuenta con el medido, recalcula las dinámicas y dice en qué minuto se cortaría la secuencia si en el Philips siguen las de antes. **Volver a…** regresa al TR programado. Si el intervalo es la mitad, el doble o una fracción pequeña del TR, pregunta antes de cambiarlo, porque también puede haber pulsos perdidos o de más. Si dejan de llegar triggers a media tarea, avisa cuándo llegó el último. Los bloques van por reloj y no se mueven. Esto se comprobó con pulsos simulados, falta hacerlo con el resonador.

Al terminar, la consola compara los triggers con las dinámicas esperadas y pregunta si el paciente hizo la tarea. Esa respuesta y los aciertos pasan al reporte.

## Planear un caso

### Antes del BOLD, con la RM previa

En **Planear**, abre **Planear desde la RM previa** y elige primero el método. Puedes preparar la sesión aunque aún no haya BOLD ni difusión.

| Método | Series de la misma RM | Qué se puede revisar |
| --- | --- | --- |
| Hiperintensidad FLAIR | T1 sin contraste y FLAIR 3D | El foco unilateral dominante. Puede incluir edema u omitir otros focos. |
| Glioma adulto antes del tratamiento | T1 sin contraste, T1 con contraste, T2 y FLAIR | [BAMF, BraTS 2021](https://zenodo.org/records/11582627). La app conserva los nombres Zona 1 y Zona 2 porque el descriptor del modelo y el [reto original](https://arxiv.org/abs/2107.02314) difieren. Revisa el componente con realce por separado. |
| Glioma adulto después del tratamiento | Las mismas cuatro secuencias | [Faking_it, BraTS 2024](https://zenodo.org/records/14001262). Separa FLAIR periférico, núcleo sin realce, componente con realce y cavidad. La máscara global excluye la cavidad. |
| Dibujar a mano | T1 sin contraste y FLAIR 3D | Máscara trazada corte por corte por el operador. |

Elige el perfil de glioma sólo cuando conozcas la indicación y el antecedente de tratamiento. Elocuente no los deduce de las imágenes. Ambos perfiles usan nnU-Net v2, partición 0, sin espejado. Las predicciones son experimentales. Su resolución de revisión es de 2 mm. El remuestreo interno a 1 mm no recupera el detalle perdido.

1. Elige una carpeta DICOM o un NIfTI por serie. Comprueba la identidad, la fecha y el contraste de cada entrada. Los nombres de las carpetas no determinan el tipo de serie. **Enviar a Spark** transmite los archivos originales con sus cabeceras. Usa sólo estudios autorizados.
2. En **Extracción cerebral y corteza**, el modo automático intenta SynthStrip, HD-BET y finalmente BET. El control Dice compara dos máscaras cerebrales. La opción FastSurfer genera una malla sobre las etiquetas corticales individuales DKT. Es una aproximación volumétrica que puede demorar varios minutos en CPU. Si no la solicitas, verás el contorno de intensidad del T1.
3. Abre **Revisar y editar en cortes**. Comprueba las series registradas en los planos axial, coronal y sagital. La rueda cambia de corte. Usa el pincel y el borrador para corregir la máscara global. Puedes deshacer y rehacer. **Recalcular en Spark** reenvía las series elegidas y la corrección. Al cambiar el contorno se retiran las subregiones previas y se calculan de nuevo el registro, las zonas de solapamiento y las sugerencias.
4. En **Ver cerebro y lesión en 3D**, arrastra para girar y ajusta la opacidad y el recorte frontal. Activa las parcelas o subregiones por separado. **Datos y método** indica la procedencia de las capas.
5. Abre cada propuesta para consultar su motivo. En **Revisar propuesta**, comprueba el hemisferio y selecciona las regiones. Si hay solapamiento precentral, revisa las opciones de mano y cara. Comprueba las limitaciones del paciente y la duración. Pulsa **Usar regiones revisadas en el plan** tras verificar el mosaico y el registro.

Las parcelas del atlas cortical Harvard-Oxford se alinean mediante una transformación afín. El visor muestra hasta seis, ordenadas por su intersección con la máscara. El volumen en mL corresponde al recuento de vóxeles multiplicado por el volumen del vóxel en mm³ y dividido entre mil. El solapamiento orienta la elección de paradigmas. No permite establecer función, dominancia ni límites de resección.

### Consultar cuánto tardó la segmentación

Abre **Solapamiento anatómico y fuentes** en el resultado de la RM previa. Para nnU-Net verás el dispositivo y los segundos de ejecución, incluida la carga del modelo. Dentro de ese tiempo se indica cuánto ocupó la predicción con su remuestreo. Si la GPU falló y la Spark repitió el cálculo en CPU, la duración incluye ambos intentos.

El registro de las series con FLIRT figura aparte. El total de la Spark incluye la preparación del resultado y excluye la transferencia de archivos y el tiempo que dedicas a la revisión. Al corregir el contorno y recalcular se utiliza la máscara que enviaste. Esa revisión no vuelve a ejecutar la red de glioma.

### Conservar la revisión para la sesión BOLD

Después de confirmar el plan puedes pulsar **Guardar RM revisada para otra sesión**. El archivo `.eloc` contiene el T1 de visualización sin cráneo, la geometría y la máscara global. Es información anatómica sensible sin cifrado propio. Guárdala sólo en almacenamiento autorizado y protegido. Conserva la correspondencia con el paciente fuera del nombre del archivo. El protocolo guardado por separado no contiene imágenes.

En **Resultados** elige el T1 de la sesión actual, selecciona el archivo `.eloc`, confirma la identidad y pulsa **Enviar y comparar los T1**. La Spark estima un registro rígido con FLIRT y remuestrea la máscara por vecino más próximo. Revisa el damero y alterna ambos T1 en los tres planos. Las pruebas de solapamiento e información mutua son controles técnicos. Si hay cambios entre sesiones, discrepancias de identidad o mala alineación, descarta el resultado. Una máscara sólo entra al análisis cuando aceptas el registro. Cambiar el T1 retira la máscara asociada.

### Señalar una región en el atlas 3D

1. En **Planear**, elige el lado de la lesión. Arrastra el cerebro para girarlo o elige una vista. Usa **Inflar** para explorar los surcos. El botón de las cuatro esquinas amplía el visor y **Esc** recupera el formulario.
2. Pasa el puntero para ver el nombre de la parcela. Un clic fija la marca naranja. En el giro precentral, por ejemplo, elige mano o cara para precisar la topografía. Si la parcela carece de regla directa, revisa las regiones del formulario.
3. Pulsa el nombre de una tarea para leer el motivo. **Abrir** la carga en la consola. En la lista de tractos, **Segunda opinión, DSI Studio** indica que esa vía sale sólo en la capa aparte del reporte, sin validar. **Ver la sesión completa** abre el orden y los tiempos.
4. Cada clic añade un punto. Cambia el hemisferio visible para marcar el otro lado. Si hay marcas en ambos, el plan pasa a bilateral. Puedes recorrer la lista, quitar una marca o deshacer cambios. **Imprimir y guardar → Guardar como protocolo…** conserva todos los puntos y las selecciones manuales.

La marca señala un vértice de la plantilla fsaverage6 con etiquetas de Destrieux. El color cubre la parcela y no representa la extensión de una lesión. El visor sirve para investigación y demostración. Comprueba la topografía en la RM del paciente antes de interpretar cualquier propuesta. La licencia de los datos está en `LICENSE-FreeSurfer.txt` junto a la aplicación.

### Revisar el protocolo

En **Planear**, pulsa **Caso nuevo** para empezar sin regiones seleccionadas. Contesta dónde está la lesión y en qué equipo se hará. En **Paciente y estudio** están la indicación, las características del paciente y el tiempo disponible. El Copiloto muestra las tareas, sus motivos, los tiempos y las posibles adaptaciones según las reglas actuales de la suite. Las propuestas y las estimaciones del modelo requieren revisión profesional.

**Imprimir y guardar → Guardar como protocolo…** conserva los ajustes del formulario en este equipo. Elige un nombre descriptivo sin identificadores. **Descargar plan** guarda el plan de procesamiento en JSON. **Abrir** carga una sola tarea con el TR del equipo. También puedes **Crear ensayo corto**. Termina o detén la corrida antes de cambiar de sección.

### Cargar la rutina en Paradigmas

1. En **Planear**, marca las regiones. La columna derecha muestra las **Tareas sugeridas** por las reglas. Quita las que no quieras, elige una o dos corridas y cambia el orden con **Subir**. En **Agregar otro paradigma…** están la biblioteca y los tuyos.
2. Pulsa **Usar en la sesión**. La lista queda a la izquierda, con la primera tarea lista y el TR del equipo. Al terminar cada corrida, la consola dice cuál sigue. El avance es de cada participante y las corridas simuladas no cuentan como hechas.
3. **Imprimir y guardar → Guardar la rutina en un archivo** la lleva a otra computadora, con tus paradigmas dentro. Allí usa **Abrir un archivo**. También abre los planes descargados con versiones anteriores. Los protocolos guardados se eligen en Sesión sin pasar por Planear.

Para que un paradigma tuyo entre solo, ábrelo en el editor y marca en **Qué evalúa** las regiones que explora. Un protocolo guardado conserva las tareas que tenía aunque después crees otros paradigmas. Si cambias sus regiones, se vuelven a considerar todos.

### Tiempos y parámetros del resonador

Elocuente no se conecta al resonador; lo único que recibe de él en vivo es el trigger. La duración de cada tarea sale de sus bloques, y las dinámicas salen de dividirla entre el TR. Lo demás está en **Tiempos y parámetros de tu equipo**, debajo del orden de la sesión, y cada valor dice de dónde sale. Los marcados con ≈ son estimados que venían en la app.

Puedes corregirlos a mano, pulsar **Leer una ExamCard** y elegir el archivo `.ExamCard` exportado de la consola, o pulsar **Leer de un estudio** y elegir una carpeta DICOM de ese mismo equipo. La app lee las cabeceras en tu computadora, propone a qué corresponde cada serie y espera tu confirmación. Toma el TR, el TE, el vóxel, los cortes y la duración real. No guarda el nombre, el expediente ni la fecha. El arranque del BOLD se calcula restando a la duración de la serie sus dinámicas por el TR.

La ExamCard dice además si la sincronía externa está apagada, cuántos dummies y dinámicas trae y si los cortes alcanzan a cubrir el cerebro. La app lo avisa antes de usar los valores. El perfil del Ambition X sale de la ExamCard de ejemplo de Philips para 1.5 T, versión 12.2. Si tu equipo usa otra, léela aquí.

## Más paradigmas

La biblioteca incluye 12 plantillas clínicas y 3 ejemplos, algunos con tareas similares. En **Paradigmas** usa **Duplicar** o **Nuevo paradigma** para preparar otra versión con texto, imágenes o audio. **Exportar** guarda un JSON de Elocuente. **Abrir archivo** lo añade a «Mis paradigmas». Usa este método para pasar tus propios paradigmas del navegador a la app o de una computadora a otra.

## Resultados

La edición personal intenta conectar al abrir con Tailscale activo. Si la Spark no estaba disponible, abre la línea **Servidor** en **Resultados** y pulsa **Reconectar mi Spark**. La autorización corresponde a cada equipo vinculado en Tailscale, no a la persona: cualquiera que use la sesión de ese equipo podría usarla. Por eso conviene vincular sólo equipos personales y no estaciones compartidas. La edición personal no tiene envío al PACS.

Para usar el servidor habitual, abre la línea **Servidor**, pulsa **Desconectar** e introduce su dirección y clave. La aplicación recuerda la dirección manual. La clave se mantiene en memoria durante la conexión y se elimina al desconectar o cerrar la consola. La API por IP usa el puerto 8790 y la conexión HTTPS usa el 8791.

Antes de enviar, comprueba el código de cada corrida, el TR, el orden de cortes y la correspondencia con sus archivos BOLD. Revisa las corridas excluidas, en especial los ensayos y las simulaciones. Selecciona el T1 y las series opcionales disponibles en el equipo. **Analizar** envía los archivos elegidos a la Spark y muestra el avance. El reporte se abre en una ventana aislada. Para comprobar el servicio sin cargar estudios propios, usa **Caso de demostración** si el servidor lo ofrece.

La prueba de sincronía del Copiloto usa la entrada de teclado; para la Lumina usa **Probar botones y trigger** en Ajustes. El registro USB serie adicional sigue disponible en la versión web compatible.

### Ver las capas del estudio procesado

Cuando termine el análisis en la Spark vinculada, pulsa **Ver estudio en 3D**. La anatomía, la máscara disponible, los mapas y las trayectorias proceden del mismo reporte, en coordenadas RAS del T1 en milímetros. El T1, las fibras y los mapas funcionales corresponden a la sesión actual. Si incorporas una máscara de la sesión anterior con el procedimiento descrito arriba, su origen se identifica en el visor y el reporte.

En **Opciones de análisis en la Spark** puedes activar MRIQC, FastSurfer para el T1 actual y MP-PCA. Este último altera la serie antes del ajuste. Cuando se desconoce el orden de cortes, el GLM de tareas añade derivadas temporales como regresores de ajuste y señala que se omitió la corrección de tiempo de corte.

Al abrir el visor aparece un mapa funcional a la vez. Puedes superponer otros. Cada tarea usa el umbral t de su reporte. El recuento de trayectorias indica cuántas se dibujan y cuántas contiene el archivo TCK. El visor puede mostrar una muestra para facilitar el giro. Comprueba en **Datos y método** si se omitió alguna capa. La ausencia de señal no descarta función. Consulta las [limitaciones de la fMRI prequirúrgica](https://pmc.ncbi.nlm.nih.gov/articles/PMC10698604/).

**Demo 3D** abre el ejemplo público ds000114 con una lesión simulada, cuatro mapas de tareas y cuatro haces. Es independiente del caso en pantalla. Uso exclusivo de investigación y demostración.

## Elo, el ayudante

Elo es el alambre con ojos que está junto al botón que sigue. En Planear y Sesión vive al pie de la columna derecha; en Resultados, de la izquierda. En una ventana angosta todo eso cabe en un renglón. La línea de arriba de su rincón se llena con lo que ya está hecho y, durante la corrida, con el tiempo. Haz clic en él o pulsa F1. **Llévame a lo que sigue** lo manda al botón que toca, **Enséñame la app** recorre las tres secciones y en la caja puedes escribir tu duda. Enter la manda, Mayúsculas y Enter hacen otro renglón, y debajo de cada respuesta propone por dónde seguir. La caja siempre está ahí: no hay que borrar nada para volver a preguntar. La charla se guarda sólo mientras la app está abierta y empieza limpia con otro participante o después de 10 minutos sin usarla. Señala los botones, pero los pulsas tú: no prepara, no detiene, no analiza y no manda imágenes.

En **Planear** puedes describir la lesión con palabras, por ejemplo «glioma en la ínsula izquierda que llega a Broca». Te dice qué regiones marcaría y sólo las marca si aceptas; también se puede deshacer. Si el lado no está escrito, o sólo dices de qué lado del cuerpo está el síntoma, te pide elegirlo.

Con la Spark conectada contesta un modelo de lenguaje que corre en ella. Recibe la pregunta, lo último que se habló y en qué vas: sección, tarea, tiempos, lo que falta de la rutina y cómo salió la última corrida. Nada de eso sale a internet ni se guarda, y no lleva el código del participante. Si da un número que no viene del manual ni de la pantalla, esa frase se quita. Los saludos y «¿cuánto falta?» los contesta la app sin el modelo. Aun así, no escribas nombres. Sin la Spark contesta buscando en su manual. No interpreta estudios ni opina sobre dominancia, márgenes o seguridad en resonancia, y como cualquier modelo puede equivocarse.

Desde que preparas la tarea hasta que termina, no se mueve, no se abre y no toma el teclado. Tampoco aparece en la pantalla del paciente ni en lo impreso. Se oculta en **Ajustes → Esta aplicación**.

También puede hablar, si la app trae las grabaciones. Viene en silencio: pulsa **Activar voz** en su charla o márcalo en **Ajustes → Esta aplicación**, donde además se elige la bocina. Lo que suena en la computadora puede llegar a los audífonos del paciente, así que con la pantalla del paciente abierta sólo habla si elegiste una bocina aparte, y si esa bocina se desconecta se queda callado. Durante la corrida nunca habla. Dice las frases con las que señala, el recorrido, los saludos y la frase con la que abre cada respuesta, que van grabadas en `app/voz/` y funcionan sin Spark; la explicación sale por escrito. Si cambias un texto, su grabación deja de usarse hasta que la repitas. Las grabaciones no están en el repositorio: si armas la app desde ahí, Elo funciona igual pero en silencio y no ofrece la voz.

El servidor usa [Ollama](https://ollama.com) en la misma máquina, con `qwen3:30b-a3b-instruct-2507-q4_K_M`. `ELOCUENTE_MODELO` elige otro y `ELOCUENTE_OLLAMA` cambia la dirección. Lo que sabe está en `app/guia_elo.js`; si cambias el nombre de un botón, cámbialo también ahí. `python3 -B pipeline/asistente.py "¿cómo cambio el TR?"` lo prueba desde la terminal.

## Vincular un equipo

La Spark reconoce a cada equipo por su identidad en Tailscale. Con el equipo encendido y conectado con tu cuenta, ejecuta en la Spark:

```sh
python3 -B pipeline/servidor_personal.py --agregar NOMBRE
```

`NOMBRE` es el que aparece en Tailscale. Sirve para Mac y para Windows, vale desde la siguiente conexión y no hace falta reiniciar. `--lista` muestra los equipos vinculados y `--quitar NOMBRE` les retira el acceso.

## Actualizar

En un equipo vinculado, **Actualizar** aparece arriba a la derecha cuando la Spark tiene una versión más nueva. La app pregunta al abrir, cada cinco minutos y al volver a su ventana. Al pulsarlo baja la versión, la comprueba y se reinicia; los paradigmas, protocolos y corridas se conservan. No se instala nada sin pulsarlo, y no se puede durante una corrida, con la pantalla del paciente abierta ni con un análisis en marcha. En **Ajustes** están la versión y **Buscar actualizaciones**.

La app instalada no se modifica, para que macOS y Windows no la bloqueen. Cada versión nueva es un solo archivo en la carpeta de datos del usuario y la abre el arranque fijo (`cargador.cjs`). Va firmada con la clave del certificado de la Spark, y la firma y el contenido se revisan al bajarla y cada vez que abre. Si una versión falla al arrancar, o dos veces no termina de abrir, la app regresa sola a la anterior. Por eso el Finder sigue mostrando el número con el que se instaló; el de uso está en **Ajustes** y en **Acerca de Elocuente**.

Para publicar un cambio, sube el número en `escritorio/package.json`, corre `pruebas/correr_todo.sh` y ejecuta:

```sh
python3 -B escritorio/publicar.py "$HERRAMIENTAS" "Qué cambió, en una frase"
```

Sólo hace falta instalar la app otra vez si cambia Electron, `cargador.cjs` o `paquetes.cjs`. En ese caso sube también `CARGADOR` en `paquetes.cjs`, y la app lo avisa en lugar de ofrecer la descarga.

## Preparación de una compilación local

La edición personal se prepara en la Spark con una única Mac conectada del mismo propietario. Ejecuta `python3 -B pipeline/servidor_personal.py --vincular` una sola vez y activa `pipeline/elocuente-personal.service` como servicio de usuario. Añade el certificado público `~/.config/elocuente-personal/servidor.pem` como cuarto argumento de `mac.py` y tercero de `windows.py`. El certificado se genera con un año de vigencia. El vínculo y la clave privada se quedan en la Spark. Para retirar el acceso a todos, detén y deshabilita el servicio de usuario. El instalador personal se distribuye exclusivamente en la red privada.

En la máquina de desarrollo se usaron Python 3 con CairoSVG y Pillow, Node.js, ZIP con soporte de enlaces simbólicos, Electron 45.8.2, @electron/packager 20.3.1 y rcodesign 0.29.0. Para generar el ejemplo desde `demo/reporte/datos`, el empaquetador ejecuta `herramientas/demo_escena.py` con el Python de DIPY de la suite. El exportador `pipeline/escena_cerebral.py` usa el entorno de gráficos de la suite con VTK, NumPy, SciPy y NiBabel. La Mac de destino sólo necesita la aplicación. Para añadir la malla DKT al ejemplo, `ELOCUENTE_DKT_DEMO` debe apuntar al NIfTI de etiquetas de la ejecución verificada de FastSurfer sobre el sujeto público. El generador comprueba las huellas de la imagen y de las etiquetas. Sin esa variable se genera el ejemplo con la superficie de intensidad.

Crea un directorio de herramientas fuera del repositorio. Instala allí el empaquetador con `npm install --ignore-scripts --save-exact @electron/packager@20.3.1`. Guarda en ese directorio los dos archivos de [Electron para Darwin](https://github.com/electron/electron/releases/tag/v45.8.2), `electron-v45.8.2-darwin-arm64.zip` y `electron-v45.8.2-darwin-x64.zip`. El script comprueba sus sumas SHA-256. Obtén [rcodesign](https://github.com/indygreg/apple-platform-rs/releases/tag/apple-codesign%2F0.29.0) para la máquina de compilación y comprueba la suma de la descarga antes de usarlo.

Desde la raíz del proyecto, ejecuta lo siguiente con las rutas de las herramientas y una carpeta de entrega nueva fuera del repositorio.

```sh
python3 -B escritorio/mac.py "$HERRAMIENTAS" "$RCODESIGN" "$ENTREGA"
```

Para Windows, guarda además `electron-v45.8.2-win32-x64.zip` y `electron-v45.8.2-win32-arm64.zip` y ejecuta lo siguiente. No hace falta una PC.

```sh
python3 -B escritorio/windows.py "$HERRAMIENTAS" "$ENTREGA"
```

La compilación usa una lista explícita de recursos. Genera el icono del Dock a partir de la marca vectorial, integra el selector de monitores y empaqueta cada arquitectura por separado. La firma local permite probar el resultado. Para publicar de forma general hace falta preparar la [firma y la notarización](https://www.electronjs.org/docs/latest/tutorial/code-signing) en macOS.

Para probar sólo la interfaz, usa `python3 escritorio/preparar.py "$TEMPORAL"` en una carpeta temporal nueva. `pruebas/correr_todo.sh "$ELECTRON" "$NODE_MODULES"` corre todas las pruebas automáticas a la vez en menos de un minuto; sin argumentos omite las de escritorio. En Linux necesita `xvfb-run` y `xfwm4`. También puedes pasar el archivo `Contents/Resources/app.asar` a cada prueba en lugar de la carpeta `app`. Los ensayos crean perfiles limpios y dejan las capturas en carpetas temporales. No sustituyen la prueba en la Mac o la PC con su proyector.
