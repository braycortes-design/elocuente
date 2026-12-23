# Prueba de la pantalla del paciente en macOS y Windows

Elocuente se puede abrir en el navegador o instalar como aplicación web. La instalación abre la consola en su propia ventana; desde ella se abre la pantalla del paciente. El servidor debe seguir disponible. No hay una copia de la aplicación para trabajar sin conexión al servidor.

## Abrir e instalar

Para la prueba, abre `app/index.html` en Chrome o Edge desde la dirección HTTPS privada de tu servidor. Para trabajar con una copia local, ejecuta `python app/servir.py` desde la raíz del repositorio y deja la terminal abierta; en Windows también puedes usar `py app/servir.py` si Python está instalado con ese comando. El servidor local abre la consola en `localhost`.

En Chrome, entra al menú **Enviar, guardar y compartir → Instalar página como aplicación**. También puede aparecer un botón de instalación en la barra de direcciones o dentro de «Abrir como aplicación», al final del panel de corrida. [Ayuda de Chrome](https://support.google.com/chrome/answer/9658361?hl=es).

En Edge, entra al menú **Más herramientas → Aplicaciones → Instalar este sitio como una aplicación**. Después puedes crear un acceso directo desde `edge://apps`. El nombre de algún menú puede variar con la versión. [Ayuda de Edge](https://support.microsoft.com/en-us/edge/install-manage-or-uninstall-apps-in-microsoft-edge).

Safari permite **Archivo → Añadir al Dock** desde macOS Sonoma 14. La app de Safari tiene su propio almacenamiento y permisos: revisa los ajustes al abrirla. La selección automática de monitores y la apertura de la ventana secundaria deben comprobarse en ese equipo; si fallan, abre la consola en Chrome o Edge. [Ayuda de Apple](https://support.apple.com/en-us/104996).

Para usarla sin instalar, guarda la consola como favorito. La pantalla del paciente tiene su propio botón de pantalla completa. Instala o guarda siempre la consola, no `paciente.html` por separado: necesita la conexión con la consola que la abrió.

## Ensayo antes de la sesión

1. Conecta el monitor externo en modo extendido. Abre la consola desde el acceso directo o el navegador y permite las ventanas emergentes del sitio.
2. Pulsa «Proyectar en el monitor del paciente». Si el navegador no permite elegir monitor, usa «Abrir en ventana» y arrastra esa ventana al monitor externo.
3. En la ventana del paciente, pulsa «Pantalla completa». Revisa instrucciones, tamaño, orientación, espejo y encuadre. Si hay audio, prueba que se escucha desde esa ventana.
4. Ejecuta una corrida de ensayo con «Practicar sin resonador». Comprueba que la consola recibe el estado del paciente y que los estímulos llegan completos. Prueba también detener y volver a preparar.
5. Para probar pulsos externos, desactiva la simulación y verifica la llegada de pulsos desde la caja en la configuración prevista. Registra cualquier pulso perdido y la correspondencia con los volúmenes. El ensayo del navegador no mide la latencia física de pantalla ni certifica la sincronización.
6. Descarga los archivos del ensayo y confirma que puedes encontrarlos. Comprueba que `Esc` permite salir de pantalla completa y que sabes detener la corrida desde la consola.

La instalación y la proyección en dos monitores requieren una prueba en cada Mac y PC que se vaya a usar. Las comprobaciones automatizadas en Chromium para Linux no sustituyen esa prueba.

## Detalles para mantenimiento

El manifiesto `app/manifest.webmanifest` usa rutas relativas para funcionar tanto bajo `/app/` como en la raíz del servidor local. Declara la consola como inicio y ventana independiente. Los iconos PNG se renderizan a partir de `app/marca/favicon.svg`, con fondo oscuro.

No se registra un service worker ni se añade una caché de paradigmas, reportes o datos. Chrome permite instalar desde su menú sin un service worker; el botón dentro de la página depende de que el navegador emita el evento de instalación. HTTPS o `localhost` permiten el contexto seguro requerido. [Criterios de Chrome](https://developer.chrome.com/blog/update-install-criteria) y [requisitos de instalación](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable).
