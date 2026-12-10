#!/usr/bin/env python3
"""Sirve Elocuente (consola de paradigmas) en http://localhost:8765 y abre la consola en el navegador.

Hace falta para dos cosas que el navegador no permite abriendo index.html con doble clic:
  - «Transmitir» a un Chromecast u otra pantalla inalámbrica (Presentation API).
  - «Pantalla completa en el proyector» con un clic desde la consola (delegación del clic).
Proyectar en un monitor por cable funciona en ambos casos.

Uso: doble clic (con Python instalado) o, en una terminal:  python servir.py
Solo escucha en esta computadora (127.0.0.1); nadie en la red puede abrirla.
"""
import functools
import http.server
import os
import webbrowser

PUERTO = 8765
AQUI = os.path.dirname(os.path.abspath(__file__))


def main():
    manejador = functools.partial(http.server.SimpleHTTPRequestHandler, directory=AQUI)
    with http.server.ThreadingHTTPServer(("127.0.0.1", PUERTO), manejador) as srv:
        url = f"http://localhost:{PUERTO}/index.html"
        print(f"Elocuente en {url}\nDeja esta ventana abierta durante el estudio. Ctrl+C para cerrar.")
        webbrowser.open(url)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
