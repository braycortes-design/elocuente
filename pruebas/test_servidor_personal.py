"""Pruebas del servicio de propietario con certificados, par y datos de prueba."""
import base64
from contextlib import contextmanager
import http.client
import json
from pathlib import Path
import shutil
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import servidor_personal as sp


class TestVinculo(unittest.TestCase):
    VINCULO = {"usuario": 37, "servidor": "100.64.0.1", "nodo": "spark", "equipos": [
        {"id": "mac-sintetica", "origen": "100.64.0.2", "sistema": "macOS", "nombre": "Mac"}]}

    @staticmethod
    def par(estable, usuario=37, **cambio):
        return {"UserProfile": {"ID": usuario}, "Node": {"StableID": estable, "User": usuario, **cambio}}

    @staticmethod
    def equipo(nombre, estable, ip, **cambio):
        return {"HostName": nombre, "DNSName": nombre.lower() + ".red.ts.example.", "ID": estable, "UserID": 37,
                "OS": "windows", "Online": True, "TailscaleIPs": [ip], **cambio}

    def test_nodo_y_propietario(self):
        v = self.VINCULO; mac = v["equipos"][0]
        self.assertTrue(sp.verificar_par(v, mac, self.par("mac-sintetica")))
        for cambio in [{"User": 1}, {"StableID": "otra"}, {"Tags": ["servidor"]}, {"Expired": True}]:
            self.assertFalse(sp.verificar_par(v, mac, self.par("mac-sintetica", **cambio)))
        self.assertFalse(sp.verificar_par(v, mac, dict(self.par("mac-sintetica"), UserProfile={"ID": 9})))
        self.assertFalse(sp.verificar_par(v, mac, {}))
        self.assertFalse(sp.verificar_par(v, None, self.par("mac-sintetica")))

    def test_vinculo_de_versiones_anteriores(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "vinculo.json"
            ruta.write_text(json.dumps({"usuario": 37, "mac": "mac-sintetica", "origen": "100.64.0.2", "servidor": "100.64.0.1", "nodo": "spark"}))
            v = sp.leer_vinculo(ruta)
            self.assertEqual(v, self.VINCULO)
            self.assertTrue(sp.verificar_par(v, sp.equipo_de(v, "100.64.0.2"), self.par("mac-sintetica")))

    def test_agregar_y_quitar_sin_reiniciar(self):
        pc = self.equipo("PC-Prueba", "pc-1", "100.64.0.9")
        ajeno, etiquetado = self.equipo("Ajena", "x", "100.64.0.10", UserID=5), self.equipo("Servidor", "y", "100.64.0.11", Tags=["tag:s"])
        apagada, linux = self.equipo("Apagada", "z", "100.64.0.12", Online=False), self.equipo("Otra", "w", "100.64.0.13", OS="linux")
        red = {"Peer": {str(i): x for i, x in enumerate([pc, ajeno, etiquetado, apagada, linux])}}
        quien = {"100.64.0.2": self.par("mac-sintetica"), "100.64.0.9": self.par("pc-1")}
        def tailscale(*orden):
            return red if orden[0] == "status" else quien[orden[-1]]
        with tempfile.TemporaryDirectory() as d, patch.object(sp, "DIRECTORIO", Path(d)), patch.object(sp, "tailscale", side_effect=tailscale), patch("builtins.print"):
            sp.guardar_vinculo(self.VINCULO)
            self.assertEqual((Path(d) / "vinculo.json").stat().st_mode & 0o777, 0o600)
            srv = sp.RedPersonal.__new__(sp.RedPersonal); srv.vinculo, srv.leido = sp.leer_vinculo(), sp.RedPersonal.fecha()
            entra = lambda ip: srv.verify_request(None, (ip, 0))
            self.assertTrue(entra("100.64.0.2")); self.assertFalse(entra("100.64.0.9"))
            for nombre in ("Ajena", "Servidor", "Apagada", "Otra", "no-existe"):
                with self.assertRaises(SystemExit): sp.agregar(nombre)
            sp.agregar("pc-prueba")
            self.assertTrue(entra("100.64.0.9")); self.assertTrue(entra("100.64.0.2")); self.assertFalse(entra("100.64.0.10"))
            sp.agregar("PC-Prueba")  # repetirlo no lo duplica
            self.assertEqual([e["nombre"] for e in sp.leer_vinculo()["equipos"]], ["Mac", "PC-Prueba"])
            quien["100.64.0.9"] = self.par("otro-nodo")  # la misma dirección, otro equipo
            self.assertFalse(entra("100.64.0.9"))
            quien["100.64.0.9"] = self.par("pc-1"); sp.quitar("PC-Prueba")
            self.assertFalse(entra("100.64.0.9")); self.assertTrue(entra("100.64.0.2"))
            with self.assertRaises(SystemExit): sp.quitar("PC-Prueba")

    def test_sin_tailscale_no_entra_nadie(self):
        srv = sp.RedPersonal.__new__(sp.RedPersonal); srv.vinculo = self.VINCULO; srv.leido = None
        with tempfile.TemporaryDirectory() as d, patch.object(sp, "DIRECTORIO", Path(d)), patch.object(sp, "tailscale", side_effect=OSError):
            for ip in ("100.64.0.2", "100.64.0.9"):
                self.assertFalse(srv.verify_request(None, (ip, 0)))


class TestAnalisisSinBold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        raiz = Path(cls.tmp.name)
        llave, cert = raiz / "prueba.key", raiz / "prueba.crt"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                        "-nodes", "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-keyout", llave, "-out", cert], check=True, stderr=subprocess.DEVNULL)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, llave)
        cls.confianza = ssl.create_default_context(cafile=str(cert))
        cls.srv = sp.base.http.server.ThreadingHTTPServer(("localhost", 0), sp.Personal)
        cls.srv.socket = tls.wrap_socket(cls.srv.socket, server_side=True)
        cls.srv.vinculo = {"equipos": [{"id": "x", "origen": cls.srv.server_address[0]}]}
        cls.srv.config = {"pacs": None}
        cls.srv.trabajos = sp.Trabajos(raiz / "trabajos", ejecutar=cls.ejecutar)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.tmp.cleanup()

    @staticmethod
    def ejecutar(d):
        entradas = Path(d) / "entradas"
        if all((entradas / r / "001.dcm").read_bytes() == r.encode() for r in ["t1", "flair"]):
            return {"estado": "borrador_revision", "propuestas": [{"id": "occipital"}]}
        raise ValueError

    def enviar(self, verbo, ruta, contenido=None, headers=None, timeout=8):
        conexion = http.client.HTTPSConnection("localhost", self.srv.server_port, context=self.confianza, timeout=timeout)
        try:
            conexion.request(verbo, ruta, body=contenido, headers={"X-Elocuente": "escritorio"} if headers is None else headers)
            res = conexion.getresponse()
            self.assertIsNone(res.getheader("Access-Control-Allow-Origin"))
            return res.status, json.loads(res.read())
        finally:
            conexion.close()

    @contextmanager
    def caso_escena(self):
        """Caso aislado: copia solo datos públicos y sustituye CASOS temporalmente."""
        demo = Path(__file__).resolve().parents[1] / "demo/reporte/datos"
        self.assertTrue((demo / "resumen.json").is_file(), "Hace falta el demo público del reporte")
        with tempfile.TemporaryDirectory(prefix="elocuente_endpoint_escena_") as temporal:
            raiz = Path(temporal)
            caso = raiz / ("a1" * 8)
            datos = caso / "reporte/datos"
            shutil.copytree(demo, datos, ignore=shutil.ignore_patterns("*.b64.txt", "*.bak_*"))
            (caso / "estado.json").write_text(json.dumps({"estado": "listo"}))
            with patch.object(sp.base, "CASOS", str(raiz)):
                yield caso, datos, "/api/casos/" + caso.name + "/escena"

    def pedir(self, ruta, **cabeceras):
        conexion = http.client.HTTPSConnection("localhost", self.srv.server_port, context=self.confianza, timeout=8)
        try:
            conexion.request("GET", ruta, headers={"X-Elocuente": "escritorio", **cabeceras})
            res = conexion.getresponse()
            return res.status, res.read()
        finally:
            conexion.close()

    def test_version_publicada(self):
        """La app publicada llega íntegra, con la ficha firmada, y la carpeta no se puede recorrer."""
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "escritorio"))
        import publicar
        with tempfile.TemporaryDirectory() as d, patch.object(sp, "VERSIONES", Path(d) / "version"):
            self.assertEqual(self.pedir("/api/version")[0], 404)
            llave, paquete = Path(self.tmp.name) / "prueba.key", Path(d) / "a.asar"
            for v in ("1.9.0", "1.10.0", "1.10.1"):
                paquete.write_bytes(v.encode() * 70000)
                publicar.dejar(paquete, v, "Cambio " + v, sp.VERSIONES, llave)
            estado, ficha = self.pedir("/api/version")
            datos = json.loads(json.loads(ficha)["datos"])
            self.assertEqual((estado, datos["version"], datos["notas"], datos["cargador"]), (200, "1.10.1", "Cambio 1.10.1", 1))
            self.assertEqual(self.pedir("/api/version/1.10.1"), (200, b"1.10.1" * 70000))
            self.assertEqual(self.pedir("/api/version/1.10.0")[0], 200)  # la anterior sigue por si alguien la bajaba
            self.assertEqual(self.pedir("/api/version/1.9.0")[0], 404)
            for ruta in ("/api/version/../../privada.pem", "/api/version/version.json", "/api/version/1.10.1/..", "/api/version/"):
                self.assertNotEqual(self.pedir(ruta)[0], 200, ruta)
            self.assertEqual(self.pedir("/api/version", Origin="https://ajena.example")[0], 403)
            for v, notas in (("1.10.1", "x"), ("1.9.9", "x"), ("2.0.0", " ")):
                with self.assertRaises(SystemExit):
                    publicar.dejar(paquete, v, notas, sp.VERSIONES, llave)

    def test_peticion_de_origen_web_rechazada(self):
        for h in [{}, {"X-Elocuente": "escritorio", "Origin": "null"}]:
            self.assertEqual(self.enviar("GET", "/api/salud", headers=h)[0], 403)
        self.assertEqual(self.enviar("GET", "/app/index.html")[0], 403)
        codigo, salud = self.enviar("GET", "/api/salud")
        self.assertEqual(codigo, 200)
        self.assertTrue(salud["ok"])
        self.assertFalse(salud["pacs"])

    def test_asistente_exige_equipo_vinculado(self):
        import asistente
        cuerpo = json.dumps({"pregunta": "¿qué sigue?"}).encode()
        with patch.object(asistente, "responder", return_value=(200, {"respuesta": "Abre la pantalla.", "accion": "siguiente"})) as r:
            self.assertEqual(self.enviar("POST", "/api/asistente", cuerpo, headers={})[0], 403)
            with patch.dict(self.srv.vinculo, equipos=[]):
                self.assertEqual(self.enviar("POST", "/api/asistente", cuerpo)[0], 403)
            r.assert_not_called()
            codigo, dato = self.enviar("POST", "/api/asistente", cuerpo)
            self.assertEqual((codigo, dato["accion"]), (200, "siguiente"))
            self.assertEqual(self.enviar("POST", "/api/asistente", b"x" * (asistente.MAX_BYTES + 1))[0], 413)
            self.assertEqual(self.enviar("POST", "/api/asistente", b"{no")[0], 400)

    def test_cola_sin_corridas(self):
        ruta = "/api/topografias"
        codigo, nuevo = self.enviar("POST", ruta)
        self.assertEqual(codigo, 200)
        ruta += "/" + nuevo["id"]
        self.assertEqual(self.enviar("POST", ruta + "/analizar")[0], 400)
        self.assertEqual(self.enviar("PUT", ruta + "/archivos/t1/serie.dcm", b"t1")[0], 400)
        for rol in ("flair", "t1"):
            destino = ruta + "/archivos/" + rol + "/001.dcm"
            self.assertEqual(self.enviar("PUT", destino, rol.encode())[0], 200)
            self.assertEqual(self.enviar("PUT", destino, rol.encode())[0], 409)
        self.assertEqual(self.enviar("POST", ruta + "/analizar")[0], 200)
        self.srv.trabajos.cola.join()
        self.assertEqual(self.enviar("GET", ruta + "/estado")[1]["estado"], "borrador_revision")
        self.assertEqual(self.enviar("POST", ruta + "/analizar")[0], 409)
        self.assertFalse(any(self.srv.trabajos.raiz.iterdir()))

    def test_escena_exige_acceso_de_escritorio_autorizado(self):
        with self.caso_escena() as (_, _, ruta):
            with patch.object(sp, "escena_del_reporte") as exportador:
                for headers in ({}, {"X-Elocuente": "web"},
                                {"X-Elocuente": "escritorio", "Origin": "null"}):
                    codigo, respuesta = self.enviar("GET", ruta, headers=headers)
                    self.assertEqual(codigo, 403)
                    self.assertEqual(set(respuesta), {"error"})
                with patch.dict(self.srv.vinculo, equipos=[]):
                    self.assertEqual(self.enviar("GET", ruta)[0], 403)
                exportador.assert_not_called()

    def test_escena_bloqueada_o_datos_externos_no_se_exportan(self):
        with self.caso_escena() as (caso, datos, ruta):
            with patch("escena_exportar.exportar_escena") as exportador:
                for estado in ("bloqueado", "en_cola", "corriendo", "error"):
                    (caso / "estado.json").write_text(json.dumps({"estado": estado}))
                    codigo, respuesta = self.enviar("GET", ruta)
                    self.assertEqual(codigo, 422)
                    self.assertEqual(set(respuesta), {"error"})
                    self.assertNotIn(str(caso), json.dumps(respuesta))
                (caso / "estado.json").write_text("no es JSON")
                self.assertEqual(self.enviar("GET", ruta)[0], 422)
                (caso / "estado.json").write_text(json.dumps({"estado": "listo"}))
                copia = caso.parent / "otro_caso"
                caso.rename(copia)
                caso.symlink_to(copia, target_is_directory=True)
                self.assertEqual(self.enviar("GET", ruta)[0], 422)
                caso.unlink()
                copia.rename(caso)
                fuera = caso.parent / "datos_publicos_fuera_del_caso"
                datos.rename(fuera)
                datos.symlink_to(fuera, target_is_directory=True)
                self.assertEqual(self.enviar("GET", ruta)[0], 422)
                exportador.assert_not_called()

    def test_escena_sin_reconstruccion_devuelve_error_seguro(self):
        with self.caso_escena() as (caso, datos, ruta):
            with patch("escena_exportar.exportar_escena", return_value=None) as exportador:
                codigo, respuesta = self.enviar("GET", ruta)
            exportador.assert_called_once_with(datos)
            self.assertEqual(codigo, 422)
            self.assertEqual(set(respuesta), {"error"})
            self.assertNotIn(str(caso), json.dumps(respuesta))

    def test_escena_get_exporta_demo_publico_real(self):
        with self.caso_escena() as (caso, datos, ruta):
            # Se ejecutan el puente y VTK reales; solo cambia el almacén de casos.
            codigo, escena = self.enviar("GET", ruta, timeout=90)
            self.assertEqual(codigo, 200)
            self.assertEqual(escena["version"], 1)
            self.assertEqual(escena["espacio"], "T1-RAS-mm")
            self.assertTrue(escena["avisos"])
            capas = escena["capas"]
            self.assertEqual(sum(c["tipo"] == "cerebro" for c in capas), 1)
            self.assertEqual(sum(c["tipo"] == "fmri" for c in capas), 4)
            self.assertEqual(sum(c["tipo"] == "tracto" for c in capas), 4)
            umbral = json.loads((datos / "resumen.json").read_text())["umbral"]
            puntos_tractos = 0
            for capa in capas:
                vertices = base64.b64decode(capa["vertices"], validate=True)
                self.assertEqual(len(vertices), capa["numero_vertices"] * 3 * 4)
                self.assertTrue(capa["fuente"])
                if capa["tipo"] == "tracto":
                    largos = base64.b64decode(capa["longitudes"], validate=True)
                    self.assertEqual(len(largos), capa["fibras_mostradas"] * 4)
                    self.assertEqual(sum(n[0] for n in struct.iter_unpack("<I", largos)), capa["numero_vertices"])
                    self.assertLessEqual(capa["fibras_mostradas"], 250)
                    puntos_tractos += capa["numero_vertices"]
                else:
                    caras = base64.b64decode(capa["caras"], validate=True)
                    self.assertEqual(len(caras), capa["numero_triangulos"] * 3 * 4)
                if capa["tipo"] == "fmri":
                    self.assertEqual(capa["umbral"], umbral)
            self.assertLessEqual(puntos_tractos, 125000)
            self.assertNotIn(str(caso.parent), json.dumps(escena))


if __name__ == "__main__":
    unittest.main()
