"""Procedencia y límites del reporte MRIQC con archivos sintéticos, sin imágenes."""
import json
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from pipeline.mriqc_reporte import preparar_mriqc, actualizar_mriqc_reporte, CLAVES


class TestMRIQCReporte(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.caso = Path(tmp.name)
        self.origen = self.caso / "mriqc"
        self.destino = self.caso / "reporte" / "datos"
        self.origen.mkdir()
        self.nombre = "sub-demo_task-motor_run-01"
        self.valores = dict(zip(CLAVES, (45.678912, 0.123456, 12.5, 1.025, 0.000003, 0.02, -0.001, 1.5)))

    def escribir(self, relativa, datos):
        ruta = self.origen / relativa
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        return ruta

    def original(self, nombre=None, version="24.0.2", html=True, **cambios):
        nombre = nombre or self.nombre
        datos = {**self.valores, "provenance": {"version": version, "software": "mriqc", "settings": {"fd_thres": 0.3}},
                 "bids_meta": {"PatientName": "NO_COPIAR", "file": "/ruta/privada"}}
        datos.update(cambios)
        archivo = self.escribir(f"sub-demo/func/{nombre}_bold.json", datos)
        if html:
            (self.origen / f"{nombre}_bold.html").write_text("<!doctype html><title>MRIQC sintético</title>", encoding="utf-8")
        return archivo

    def test_preserva_valores_fuentes_y_umbral_real(self):
        self.original()
        datos = preparar_mriqc(self.origen, self.destino, {self.nombre + "_bold.nii.gz": "Mano"})
        self.assertEqual(datos["estado"], "disponible")
        fila = datos["corridas"][0]
        self.assertEqual(fila["serie"], "Mano")
        self.assertEqual(datos["versiones"], ["24.0.2"])
        self.assertEqual(fila["fd_umbral_mm"], 0.3)
        metricas = {m["clave"]: m for m in fila["metricas"]}
        self.assertEqual({k: m["valor"] for k, m in metricas.items()}, self.valores)
        self.assertIn("0.3 mm", metricas["fd_perc"]["nombre"])
        self.assertEqual(metricas["fwhm_avg"]["unidad"], "vóxeles")
        self.assertNotIn("crudo", metricas["tsnr"]["nombre"])
        self.assertTrue(all(m["fuente"].endswith("_bold.json#" + k) for k, m in metricas.items()))
        extracto = json.loads((self.destino / fila["json"]).read_text())
        self.assertNotIn("bids_meta", extracto)
        self.assertNotIn("NO_COPIAR", json.dumps(extracto))
        self.assertEqual(extracto["aor"], 0.000003)
        self.assertEqual(extracto["fuentes"]["aor"], metricas["aor"]["fuente"])
        self.assertTrue((self.destino / fila["html"]).is_file())

    def test_original_tiene_prioridad_sobre_resumen_redondeado(self):
        self.original(version="25.0.0")
        self.escribir("mriqc_resumen.json", {"version": "MRIQC 24.0.2", "corridas": [{"corrida": self.nombre, "tsnr": 999}]})
        fila = preparar_mriqc(self.origen)["corridas"][0]
        self.assertEqual(fila["version"], "25.0.0")
        self.assertEqual(fila["metricas"][0]["valor"], self.valores["tsnr"])

    def test_conserva_version_diferente_por_corrida(self):
        self.original()
        self.original("sub-demo_task-verbs_run-02", version="25.0.0")
        datos = preparar_mriqc(self.origen)
        self.assertEqual(datos["versiones"], ["24.0.2", "25.0.0"])
        self.assertEqual([c["version"] for c in datos["corridas"]], ["24.0.2", "25.0.0"])

    def test_no_inventa_version_umbral_ni_numeros(self):
        self.original(provenance={}, tsnr=True, fd_mean=float("nan"), aor=float("inf"))
        datos = preparar_mriqc(self.origen, self.destino)
        fila = datos["corridas"][0]
        self.assertIsNone(fila["version"])
        self.assertIsNone(fila["fd_umbral_mm"])
        self.assertEqual(datos["estado"], "parcial")
        metricas = {m["clave"]: m for m in fila["metricas"]}
        for clave in ("tsnr", "fd_mean", "aor"):
            self.assertIsNone(metricas[clave]["valor"])
        self.assertIn("no registrado", metricas["fd_perc"]["nombre"])
        json.dumps(datos, allow_nan=False)

    def test_resumen_legado_declara_su_limitacion(self):
        self.escribir("mriqc_resumen.json", {"version": "MRIQC 24.0.2", "corridas": [{"corrida": self.nombre, **self.valores}]})
        datos = preparar_mriqc(self.origen, self.destino)
        fila = datos["corridas"][0]
        self.assertEqual(datos["estado"], "parcial")
        self.assertIn("resumen", " ".join(fila["avisos"]))
        self.assertEqual(fila["metricas"][0]["fuente"], "mriqc_resumen.json#corridas/0/tsnr")
        self.assertIsNone(fila["fd_umbral_mm"])

    def test_resumen_nuevo_sigue_siendo_legible_sin_original(self):
        original = self.original()
        resumen = preparar_mriqc(self.origen)
        resumen["corridas"][0]["metricas"].reverse()
        self.escribir("mriqc_resumen.json", resumen)
        original.unlink()
        fila = preparar_mriqc(self.origen, self.destino)["corridas"][0]
        self.assertEqual(fila["fd_umbral_mm"], 0.3)
        self.assertEqual(fila["metricas"][0]["valor"], self.valores["tsnr"])
        self.assertIsNotNone(fila["html"])
        extracto = json.loads((self.destino / fila["json"]).read_text())
        for metrica in fila["metricas"]:
            fuente, fragmento = metrica["fuente"].split("#", 1)
            self.assertEqual(fuente, "mriqc_resumen.json")
            valor = resumen
            for paso in fragmento.split("/"):
                valor = valor[int(paso)] if isinstance(valor, list) else valor[paso]
            self.assertEqual(valor, metrica["valor"])
            self.assertEqual(extracto["fuentes"][metrica["clave"]], metrica["fuente"])

    def test_asocia_por_nombre_no_por_orden_y_avisa_si_falta_corrida(self):
        self.original()
        otro = "sub-demo_task-verbs_run-02"
        self.original(otro)
        corridas = [{"bold": otro + "_bold.nii.gz", "serie": "Verbos"},
                    {"bold": self.nombre + "_bold.nii.gz", "serie": "Motor"},
                    {"bold": "sub-demo_task-rest_run-03_bold.nii.gz", "serie": "Reposo"}]
        datos = preparar_mriqc(self.origen, corridas=corridas)
        self.assertEqual({c["corrida"]: c["serie"] for c in datos["corridas"]}, {self.nombre: "Motor", otro: "Verbos"})
        self.assertIn("Reposo", " ".join(datos["avisos"]))
        self.assertEqual(datos["estado"], "parcial")

    def test_estructura_con_sesion(self):
        original = self.original()
        destino = self.origen / "sub-demo" / "ses-test" / "func" / original.name
        destino.parent.mkdir(parents=True)
        original.rename(destino)
        fila = preparar_mriqc(self.origen)["corridas"][0]
        self.assertIn("ses-test/func/", fila["fuente"])

    def test_corrida_sin_identificador_bids_impide_declarar_caso_completo(self):
        self.original()
        corridas = [{"bold": self.nombre + "_bold.nii.gz", "serie": "Motor"},
                    {"serie": "Reposo", "dominio": "reposo"}]
        datos = preparar_mriqc(self.origen, corridas=corridas)
        self.assertEqual(datos["estado"], "parcial")
        self.assertEqual(len(datos["corridas"]), 1)
        self.assertEqual(datos["corridas"][0]["serie"], "Motor")
        aviso = " ".join(datos["avisos"])
        self.assertIn("Reposo", aviso)
        self.assertIn("identificador BIDS", aviso)

    def test_sin_resultados_o_json_danado_no_bloquea_reporte(self):
        for carpeta in (self.caso / "ausente", self.origen):
            with self.subTest(carpeta=carpeta.name):
                datos = preparar_mriqc(carpeta, self.destino)
                self.assertEqual(datos["estado"], "no_disponible")
                self.assertTrue(datos["avisos"])
        ruta = self.original()
        ruta.write_text("{truncado", encoding="utf-8")
        self.escribir("mriqc_resumen.json", {"corridas": "incorrecto"})
        datos = preparar_mriqc(self.origen, self.destino)
        self.assertEqual(datos["estado"], "no_disponible")
        self.assertGreater(len(datos["avisos"]), 1)

    def test_no_copia_html_fuera_de_mriqc(self):
        externo = self.caso / "externo.html"
        externo.write_text("NO_COPIAR", encoding="utf-8")
        for enlace in ("../externo.html", str(externo), "https://example.test/informe.html"):
            with self.subTest(enlace=enlace):
                self.escribir("mriqc_resumen.json", {"corridas": [{"corrida": self.nombre, "html": enlace, **self.valores}]})
                fila = preparar_mriqc(self.origen, self.destino)["corridas"][0]
                self.assertIsNone(fila["html"])

    def test_no_sigue_enlaces_a_fuentes_fuera_de_mriqc(self):
        archivo = self.original(html=False)
        externo = self.caso / "externo.json"
        archivo.rename(externo)
        archivo.symlink_to(externo)
        datos = preparar_mriqc(self.origen, self.destino)
        self.assertEqual(datos["estado"], "no_disponible")
        self.assertEqual(datos["corridas"], [])

    def test_actualizacion_preserva_resto_y_respalda_resumen(self):
        self.original()
        self.destino.mkdir(parents=True)
        resumen = self.destino / "resumen.json"
        antes = {"qc": [{"tsnr": 123}], "mapas": [{"archivo": "mapa.nii.gz"}]}
        resumen.write_text(json.dumps(antes), encoding="utf-8")
        indice = self.destino.parent / "index.html"
        indice.write_text("plantilla anterior", encoding="utf-8")
        (self.caso / "para_reporte.json").write_text(json.dumps({"resumenes": [{"bold": self.nombre + "_bold.nii.gz", "serie": "Mano"}]}))
        self.assertTrue(actualizar_mriqc_reporte(self.caso))
        despues = json.loads(resumen.read_text())
        self.assertEqual(despues["qc"], antes["qc"])
        self.assertEqual(despues["mapas"], antes["mapas"])
        self.assertEqual(despues["mriqc"]["corridas"][0]["serie"], "Mano")
        respaldos = list(self.destino.glob("resumen.json.bak_mriqc_*"))
        self.assertEqual(len(respaldos), 1)
        self.assertEqual(json.loads(respaldos[0].read_text()), antes)
        plantilla = Path(__file__).resolve().parents[1] / "demo" / "reporte" / "index.html"
        self.assertEqual(indice.read_bytes(), plantilla.read_bytes())
        respaldo_html = list(indice.parent.glob("index.html.bak_mriqc_*"))
        self.assertEqual(len(respaldo_html), 1)
        self.assertEqual(respaldo_html[0].read_text(), "plantilla anterior")

    def test_respalda_fuentes_reemplazadas_y_no_duplica_copias_identicas(self):
        self.original()
        fila = preparar_mriqc(self.origen, self.destino)["corridas"][0]
        extracto = self.destino / fila["json"]
        html = self.destino / fila["html"]
        anterior = extracto.read_text()
        self.original(tsnr=24.0)
        (self.origen / f"{self.nombre}_bold.html").write_text("HTML actualizado", encoding="utf-8")
        preparar_mriqc(self.origen, self.destino)
        preparar_mriqc(self.origen, self.destino)
        respaldos = list(extracto.parent.glob(extracto.name + ".bak_mriqc_*"))
        self.assertEqual(len(respaldos), 1)
        self.assertEqual(respaldos[0].read_text(), anterior)
        self.assertEqual(len(list(html.parent.glob(html.name + ".bak_mriqc_*"))), 1)

    def test_main_actualiza_reporte_tras_mriqc_sin_reprocesar_mapas(self):
        from pipeline import mriqc_caso
        self.original()
        (self.caso / "bids").mkdir()
        self.destino.mkdir(parents=True)
        resumen = self.destino / "resumen.json"
        resumen.write_text('{"mapas": [{"nombre": "Mano"}]}', encoding="utf-8")
        with patch("sys.argv", ["mriqc_caso.py", str(self.caso)]), \
                patch.object(mriqc_caso.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as ejecutar, \
                redirect_stdout(io.StringIO()):
            mriqc_caso.main()
        self.assertEqual(ejecutar.call_count, 1)
        self.assertIn("--no-sub", ejecutar.call_args.args[0])
        self.assertIn("--notrack", ejecutar.call_args.args[0])
        datos = json.loads(resumen.read_text())
        self.assertEqual(datos["mapas"], [{"nombre": "Mano"}])
        self.assertEqual(datos["mriqc"]["corridas"][0]["metricas"][0]["valor"], self.valores["tsnr"])
        compatibilidad = json.loads((self.origen / "mriqc_resumen.json").read_text())
        self.assertEqual(compatibilidad["version"], "24.0.2")
        self.assertEqual(compatibilidad["etiquetas"], {d["clave"]: d["nombre"] for d in compatibilidad["definiciones"]})
        self.assertEqual({k: compatibilidad["corridas"][0][k] for k in CLAVES}, self.valores)
        self.assertEqual(compatibilidad["corridas"][0]["metricas"][0]["valor"], self.valores["tsnr"])

    def test_actualizacion_sin_reporte_no_lo_crea(self):
        self.assertFalse(actualizar_mriqc_reporte(self.caso))
        self.assertFalse(self.destino.exists())


if __name__ == "__main__":
    unittest.main()
