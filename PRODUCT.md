# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Jurado del premio:** profesores de radiología y neurorradiología que evalúan la suite. Leen el README para entender el método y juzgar su rigor clínico.
- **Colaboradores técnicos:** quien instala, corre o modifica el código en la computadora de análisis del hospital. Lo leen como manual.
- **Uso clínico (de la suite, no del README):** técnicos y residentes en el cuarto de control del resonador; el neurorradiólogo que revisa el reporte; el neurocirujano que recibe las series en el navegador quirúrgico.

## Product Purpose

Elocuente by RadCortex es una suite abierta de planeación prequirúrgica con fMRI y tractografía para los resonadores Philips Ambition X 1.5 T e Ingenia 3 T del hospital. Cubre el estudio completo:
- **Antes:** el copiloto arma el protocolo.
- **Durante:** la consola proyecta los paradigmas, sincronizada por la caja de trigger.
- **Después:** el servidor de análisis entrega un reporte navegable y series DICOM para PACS y neuronavegación.

El éxito del README es doble: que el jurado entienda cómo se hace el mapa y confíe en el método, y que un técnico pueda instalarlo y usarlo.

## Positioning

Alternativa abierta y auditable al software comercial de planeación prequirúrgica. Corre en una computadora del propio hospital sin que los datos salgan, y está hecha alrededor de los dos equipos Philips concretos del servicio. La lleva desde el protocolo hasta el quirófano, con el bisturí virtual midiendo el margen entre la lesión y lo elocuente.

## Operating Context

- Cuarto de control del resonador: laptop con la consola, monitor extendido o proyector hacia el bore, caja de trigger por USB.
- Computadora de análisis: cualquier servidor Linux (ARM64 o x86-64), accesible sólo por una red privada, con AFNI, FSL y DIPY.
- Entregables: reporte web (NiiVue) y series DICOM (color para PACS, 12 bit para Brainlab/StealthStation).
- El README vive en un repositorio privado de GitHub. Sólo admite Markdown e imágenes (SVG, PNG, GIF); no corre JS ni CSS propio.

## Capabilities and Constraints

- Etapas: conversión, control de calidad, GLM de tarea, reposo por conectividad de semilla, parénquima, lateralidad, tractografía CSD, bisturí virtual, DICOM y reporte.
- Estado: demostración, no diagnóstico. Sin validación local aún.
- No se publican casos ni datos de pacientes: ni en el README ni en sus figuras.

## Brand Commitments

- Nombre «Elocuente», respaldo «by RadCortex».
- Logo existente en `marca/` (logo_claro.svg, logo_oscuro.svg, marca animada): haz de fibras turquesa alrededor de una barra, con nodos ámbar.
- El usuario rechazó como AI slop un primer juego de infografías SVG en tema oscuro: tarjetas redondeadas, circulitos numerados, chips mono, manchas brillantes, cerebros de silueta. Rechazó en particular sus subtítulos y su tipografía.

## Evidence on Hand

- Interfaz real que se puede capturar sin datos de pacientes: consola (`app/index.html`), copiloto (`app/copiloto.html`), página de análisis (`app/analisis.html`).
- Esquema de la caja de trigger: `caja_trigger/esquema.svg`.
- Atlas y plantillas públicas en FSL (MNI152, Harvard-Oxford, JHU), aptos para dibujar anatomía real sin pacientes.
- Datos públicos de OpenNeuro (ds000114, ds000030). Aun así, no se muestran como casos.
- Ausencias: no hay validación clínica, usuarios reales, testimonios ni cifras de desempeño; no inventarlas.

## Product Principles

1. Rigor visible: cada número dice de dónde sale y cada umbral se justifica.
2. Nada sale del hospital.
3. Hecho para estos dos equipos, no genérico.
4. Del protocolo al quirófano: una sola herramienta por todo el recorrido.
5. Honestidad sobre los límites: demostración, no diagnóstico.
