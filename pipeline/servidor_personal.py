#!/usr/bin/env python3
"""Servidor opcional para los equipos del mismo propietario en Tailscale.

Es independiente del servidor con clave. No lee su configuración ni sirve su
carpeta de casos. Sólo atiende a los nodos concretos que se vincularon (Mac o
Windows) y comprueba la identidad que tailscaled atribuye a cada conexión,
además de TLS con certificado privado.

    servidor_personal.py --vincular          crea el certificado y vincula la Mac
    servidor_personal.py --lista             equipos vinculados
    servidor_personal.py --agregar NOMBRE    vincula otro equipo tuyo, conectado en ese momento
    servidor_personal.py --quitar NOMBRE     le retira el acceso

Los cambios de la lista valen desde la siguiente conexión, sin reiniciar.
"""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading

import servidor_analisis as base
from trabajos_topografia import Trabajos
from escena_exportar import escena_del_reporte

DIRECTORIO = Path.home() / ".config" / "elocuente-personal"
PUERTO = 8794
VERSIONES = Path.home() / ".local" / "share" / "elocuente-personal" / "version"  # las deja escritorio/publicar.py


def tailscale(*args):
    return json.loads(subprocess.check_output(["tailscale", *args], stderr=subprocess.DEVNULL,
                                              timeout=6))


def privada(nodo):
    return str(next(ipaddress.ip_address(ip) for ip in nodo["TailscaleIPs"]
                    if ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10")))


def leer_vinculo(ruta=None):
    """El vínculo guardado. Los primeros traían una sola Mac, sin lista de equipos."""
    v = json.loads((ruta or DIRECTORIO / "vinculo.json").read_text())
    if "equipos" not in v:
        v["equipos"] = [dict(id=v.pop("mac"), origen=v.pop("origen"), sistema="macOS", nombre="Mac")]
    return v


def guardar_vinculo(v):
    # Se reemplaza de una vez: el servicio puede leerlo mientras se escribe.
    nuevo = DIRECTORIO / "vinculo.json.nuevo"
    nuevo.write_text(json.dumps(v))
    nuevo.chmod(0o600)
    nuevo.replace(DIRECTORIO / "vinculo.json")


def equipo_de(vinculo, origen):
    return next((e for e in vinculo.get("equipos", []) if e.get("origen") == origen), None)


def verificar_par(vinculo, equipo, par):
    nodo = par.get("Node") or {}
    return bool(vinculo.get("usuario") and equipo and equipo.get("id") and
                nodo.get("StableID") == equipo["id"] and
                nodo.get("User") == vinculo["usuario"] == (par.get("UserProfile") or {}).get("ID") and
                not nodo.get("Tags") and not nodo.get("Expired") and not nodo.get("IsWireGuardOnly"))


def describir(par):
    return dict(id=par["ID"], origen=privada(par), sistema=par["OS"], nombre=par.get("HostName") or "equipo")


def agregar(nombre):
    """Vincula un equipo del mismo propietario. Se pide por su nombre para no abrir la puerta a otro."""
    v, red = leer_vinculo(), tailscale("status", "--json")
    buscado = nombre.strip().lower()
    hay = [p for p in red["Peer"].values()
           if buscado in ((p.get("HostName") or "").lower(), (p.get("DNSName") or "").split(".")[0].lower())]
    if len(hay) != 1:
        raise SystemExit("No hay un equipo con ese nombre." if not hay else "Hay varios con ese nombre. Usa el de Tailscale.")
    par = hay[0]
    if par.get("OS") not in ("macOS", "windows") or par.get("UserID") != v["usuario"] or par.get("Tags"):
        raise SystemExit("Sólo se vincula una Mac o una PC con Windows de la misma cuenta.")
    if not par.get("Online"):
        raise SystemExit("Enciende el equipo y conecta Tailscale para comprobar su identidad.")
    nuevo = describir(par)
    if not verificar_par(v, nuevo, tailscale("whois", "--json", nuevo["origen"])):
        raise SystemExit("La identidad del equipo no se pudo confirmar.")
    v["equipos"] = [e for e in v["equipos"] if e["id"] != nuevo["id"] and e["origen"] != nuevo["origen"]] + [nuevo]
    guardar_vinculo(v)
    print("Vinculado:", nuevo["nombre"], "(" + nuevo["sistema"] + ")")


def quitar(nombre):
    v = leer_vinculo()
    quedan = [e for e in v["equipos"] if e["nombre"].lower() != nombre.strip().lower()]
    if len(quedan) == len(v["equipos"]):
        raise SystemExit("Ese equipo no está vinculado.")
    v["equipos"] = quedan
    guardar_vinculo(v)
    print("Ya no tiene acceso:", nombre)


def vincular():
    red = tailscale("status", "--json")
    yo = red["Self"]
    if red["BackendState"] != "Running" or not yo.get("UserID") or yo.get("Tags"):
        raise SystemExit("Inicia Tailscale con una cuenta personal.")
    candidatos = [p for p in red["Peer"].values() if p.get("OS") == "macOS"
                  and p.get("UserID") == yo["UserID"] and not p.get("Tags")]
    if len(candidatos) != 1 or not candidatos[0].get("Online"):
        raise SystemExit("Se necesita una única Mac del propietario y debe estar conectada.")
    mac = candidatos[0]
    equipo = describir(mac)
    vinculo = dict(usuario=yo["UserID"], servidor=privada(yo), nodo=yo["ID"], equipos=[equipo])
    if not verificar_par(vinculo, equipo, tailscale("whois", "--json", equipo["origen"])):
        raise SystemExit("La identidad de la Mac no se pudo confirmar.")
    DIRECTORIO.mkdir(mode=0o700, parents=True, exist_ok=False)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                    "-sha256", "-days", "365", "-nodes", "-subj", "/CN=Elocuente",
                    "-addext", "subjectAltName=IP:" + vinculo["servidor"],
                    "-addext", "extendedKeyUsage=serverAuth", "-keyout", str(DIRECTORIO / "privada.pem"),
                    "-out", str(DIRECTORIO / "servidor.pem")], check=True, stderr=subprocess.DEVNULL)
    guardar_vinculo(vinculo)
    print("Mac verificada y vinculada. El certificado público ya está disponible para el instalador.")


class RedPersonal(base.http.server.ThreadingHTTPServer):
    def __init__(self, vinculo, contexto):
        self.vinculo, self.leido = vinculo, self.fecha()
        self.contexto = contexto
        self.config = {"pacs": None}
        super().__init__((vinculo["servidor"], PUERTO), Personal, bind_and_activate=False)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b"tailscale0")
        self.server_bind()
        self.server_activate()

    @staticmethod
    def fecha():
        try:
            return (DIRECTORIO / "vinculo.json").stat().st_mtime_ns
        except OSError:
            return None

    def al_dia(self):
        """Relee la lista si cambió. El servidor, su nodo y su dueño quedan como al arrancar."""
        fecha = self.fecha()
        if fecha != self.leido:
            equipos = leer_vinculo()["equipos"] if fecha else []
            self.vinculo, self.leido = {**self.vinculo, "equipos": equipos}, fecha
        return self.vinculo

    def verify_request(self, request, client_address):
        try:
            vinculo = self.al_dia()
            equipo = equipo_de(vinculo, client_address[0])
            return bool(equipo) and verificar_par(vinculo, equipo, tailscale("whois", "--json", client_address[0]))
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError, KeyError):
            return False

    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(10)
            with self.contexto.wrap_socket(request, server_side=True) as tls:
                tls.settimeout(90)
                super().process_request_thread(tls, client_address)
        except OSError:
            request.close()

    def handle_error(self, request, client_address):
        # No registrar encabezados, direcciones ni rutas.
        print("Solicitud interrumpida.", file=sys.stderr)


class Personal(base.Manejador):
    def log_message(self, *args):
        pass

    def cabeceras_cors(self):
        # La consola usa el proceso principal de Electron. Ningún origen web recibe permiso.
        self.send_header("X-Content-Type-Options", "nosniff")

    def autorizado(self):
        # verify_request ya exigió el nodo concreto antes de aceptar TLS.
        if (isinstance(self.connection, ssl.SSLSocket) and
                equipo_de(self.server.vinculo, self.client_address[0]) and
                self.headers.get("X-Elocuente") == "escritorio" and not self.headers.get("Origin")):
            return True
        self.close_connection = True
        self.json_({"error": "Solicitud no autorizada."}, 403)
        return False

    def parse_request(self):
        if not super().parse_request():
            return False
        if self.command == "GET" and re.fullmatch(r"/casos/[a-f0-9]{16}/reporte/.*", self.path):
            return True
        if not self.autorizado():
            return False
        if not self.path.startswith("/api/") or self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            self.json_({"error": "Solicitud no autorizada."}, 403)
            return False
        return True

    def do_GET(self):
        coincidencia = re.fullmatch(r"/api/casos/([a-f0-9]{16})/escena", self.path)
        if coincidencia:
            modelo = escena_del_reporte(Path(base.CASOS) / coincidencia[1])
            if not modelo:
                return self.json_({"error": "No hay una reconstrucción disponible para este reporte. Revisa sus series."}, 422)
            return self.json_(modelo)
        if self.path.startswith("/api/topografias/"):
            return self.server.trabajos.atender(self)
        if self.path == "/api/version":
            return self.version("version.json", "application/json")
        if paquete := re.fullmatch(r"/api/version/(\d{1,4}\.\d{1,4}\.\d{1,4})", self.path):
            return self.version(f"elocuente-{paquete[1]}.asar", "application/octet-stream")
        return super().do_GET()

    def version(self, nombre, tipo):
        """La app publicada para los equipos vinculados. La firma se comprueba en cada equipo, no aquí."""
        try:
            archivo = open(VERSIONES / nombre, "rb")
        except OSError:
            return self.json_({"error": "No hay una versión publicada."}, 404)
        with archivo:
            self.send_response(200)
            self.cabeceras_cors()
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(os.fstat(archivo.fileno()).st_size))
            self.end_headers()
            shutil.copyfileobj(archivo, self.wfile, 1 << 18)

    def do_POST(self):
        if self.path.startswith("/api/topografias"):
            return self.server.trabajos.atender(self)
        return super().do_POST()

    def do_PUT(self):
        if self.path.startswith("/api/topografias/"):
            return self.server.trabajos.atender(self)
        return super().do_PUT()


def servir():
    vinculo = leer_vinculo()
    yo = tailscale("status", "--json")["Self"]
    if (yo["ID"] != vinculo["nodo"] or yo["UserID"] != vinculo["usuario"]
            or privada(yo) != vinculo["servidor"] or yo.get("Tags")):
        raise SystemExit("La identidad de la Spark ha cambiado.")
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.load_cert_chain(DIRECTORIO / "servidor.pem", DIRECTORIO / "privada.pem")
    almacen = Path.home() / ".local" / "share" / "elocuente-personal"
    base.CASOS = str(almacen / "casos")
    os.makedirs(base.CASOS, mode=0o700, exist_ok=True)
    with RedPersonal(vinculo, contexto) as servidor:
        servidor.trabajos = Trabajos(almacen / "temporales")
        threading.Thread(target=base.trabajador, daemon=True).start()
        servidor.serve_forever()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--vincular", action="store_true")
    parser.add_argument("--lista", action="store_true")
    parser.add_argument("--agregar", metavar="NOMBRE")
    parser.add_argument("--quitar", metavar="NOMBRE")
    args = parser.parse_args()
    if args.vincular:
        vincular()
    elif args.lista:
        print("\n".join(e["nombre"] + " (" + e["sistema"] + ")" for e in leer_vinculo()["equipos"]) or "Ninguno")
    elif args.agregar:
        agregar(args.agregar)
    elif args.quitar:
        quitar(args.quitar)
    else:
        servir()
