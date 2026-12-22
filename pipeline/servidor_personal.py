#!/usr/bin/env python3
"""Servidor opcional para una Mac del mismo propietario en Tailscale.

Es independiente del servidor con clave. No lee su configuración ni sirve su
carpeta de casos. Usa el nodo concreto fijado al vincular y la identidad que
tailscaled atribuye a cada conexión, además de TLS con certificado privado.
"""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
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


def tailscale(*args):
    return json.loads(subprocess.check_output(["tailscale", *args], stderr=subprocess.DEVNULL,
                                              timeout=6))


def privada(nodo):
    return str(next(ipaddress.ip_address(ip) for ip in nodo["TailscaleIPs"]
                    if ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10")))


def verificar_par(identidad, par):
    nodo = par.get("Node") or {}
    return bool(identidad.get("usuario") and identidad.get("mac") and
                nodo.get("StableID") == identidad["mac"] and
                nodo.get("User") == identidad["usuario"] == (par.get("UserProfile") or {}).get("ID") and
                not nodo.get("Tags") and not nodo.get("Expired") and not nodo.get("IsWireGuardOnly"))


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
    identidad = dict(usuario=yo["UserID"], mac=mac["ID"], origen=privada(mac),
                     servidor=privada(yo), nodo=yo["ID"])
    if not verificar_par(identidad, tailscale("whois", "--json", identidad["origen"])):
        raise SystemExit("La identidad de la Mac no se pudo confirmar.")
    DIRECTORIO.mkdir(mode=0o700, parents=True, exist_ok=False)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                    "-sha256", "-days", "365", "-nodes", "-subj", "/CN=Elocuente",
                    "-addext", "subjectAltName=IP:" + identidad["servidor"],
                    "-addext", "extendedKeyUsage=serverAuth", "-keyout", str(DIRECTORIO / "privada.pem"),
                    "-out", str(DIRECTORIO / "servidor.pem")], check=True, stderr=subprocess.DEVNULL)
    (DIRECTORIO / "vinculo.json").write_text(json.dumps(identidad))
    print("Mac verificada y vinculada. El certificado público ya está disponible para el instalador.")


class RedPersonal(base.http.server.ThreadingHTTPServer):
    def __init__(self, identidad, contexto):
        self.identidad = identidad
        self.contexto = contexto
        self.config = {"pacs": None}
        super().__init__((identidad["servidor"], PUERTO), Personal, bind_and_activate=False)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b"tailscale0")
        self.server_bind()
        self.server_activate()

    def verify_request(self, request, client_address):
        if client_address[0] != self.identidad["origen"]:
            return False
        try:
            par = tailscale("whois", "--json", client_address[0])
            return verificar_par(self.identidad, par)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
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
                self.client_address[0] == self.server.identidad["origen"] and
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
        return super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/topografias"):
            return self.server.trabajos.atender(self)
        return super().do_POST()

    def do_PUT(self):
        if self.path.startswith("/api/topografias/"):
            return self.server.trabajos.atender(self)
        return super().do_PUT()


def servir():
    identidad = json.loads((DIRECTORIO / "vinculo.json").read_text())
    yo = tailscale("status", "--json")["Self"]
    if (yo["ID"] != identidad["nodo"] or yo["UserID"] != identidad["usuario"]
            or privada(yo) != identidad["servidor"] or yo.get("Tags")):
        raise SystemExit("La identidad de la Spark ha cambiado.")
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.load_cert_chain(DIRECTORIO / "servidor.pem", DIRECTORIO / "privada.pem")
    almacen = Path.home() / ".local" / "share" / "elocuente-personal"
    base.CASOS = str(almacen / "casos")
    os.makedirs(base.CASOS, mode=0o700, exist_ok=True)
    with RedPersonal(identidad, contexto) as servidor:
        servidor.trabajos = Trabajos(almacen / "temporales")
        threading.Thread(target=base.trabajador, daemon=True).start()
        servidor.serve_forever()


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--vincular", action="store_true")
    args = parser.parse_args()
    vincular() if args.vincular else servir()
