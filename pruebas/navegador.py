"""Chromium para las pruebas: el que pide Playwright o, si falta, el más nuevo que ya esté descargado."""
from pathlib import Path


def abrir(p, **opciones):
    if not Path(p.chromium.executable_path).exists():
        hay = sorted(Path.home().glob(".cache/ms-playwright/chromium-*/chrome-linux*/chrome"))
        if hay:
            opciones["executable_path"] = str(hay[-1])
    return p.chromium.launch(**opciones)
