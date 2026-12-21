"""Regresiones del borrador y distancias sobre datos sintéticos, sin AFNI o pacientes."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from pipeline.estructurado import redactar


class TestReporte(unittest.TestCase):
    def setUp(self):
        self.corrida = {
            "serie": "Motor · dedos", "dominio": "motor",
            "resumen": {"TR": 1.25, "blur_mm": 3, "gl": 100},
            "desempeno": {"hizo_tarea": "si", "entrenado": True},
        }
        self.mapa = {"nombre": "Dedos", "umbral": 3.390, "vol_mm3": 368, "regiones": []}
        self.datos = {"mapas": [self.mapa], "qc": [{"mov": "0.1 mm", "censura": 2, "gl": 100}]}

    def test_sin_lesion_o_atlas_con_senal_y_tractos(self):
        bisturi = {"lesion": None, "estructuras": [
            {"nombre": "Dedos", "tipo": "corteza"}, {"nombre": "CST izquierdo", "tipo": "haz"}
        ]}
        texto = redactar(self.datos, {}, [self.corrida], bisturi)
        self.assertIn("CST izquierdo", texto)
        self.assertIn("señal BOLD positiva", texto)
        self.assertIn("0.368 mL", texto)
        self.assertNotIn("sin activación cortical", texto)
        self.assertNotIn("mm de la máscara", texto)

    def test_mapa_vacio_con_lesion(self):
        self.mapa["vol_mm3"] = 0
        self.datos["motor"] = [{"nombre": "Dedos", "t": 0, "vol_mm3": 0, "hemisferio": "derecho"}]
        texto = redactar(self.datos, {}, [self.corrida], {"lesion": {"vol_ml": 3}, "estructuras": []})
        self.assertIn("ningún vóxel", texto)
        self.assertIn("Sin estructuras medibles", texto)
        self.assertIn("no excluye función", texto)
        self.assertNotIn("Pico de", texto)
        self.assertNotIn("riesgo bajo", texto)

    def test_lateralidad_no_evaluable_oculta_valor_subumbral(self):
        region = {"li_bootstrap": None, "lado": "sin activación suficiente"}
        self.datos["lateralidad"] = {
            "global": {"li_bootstrap": 0.72, "lado": "no evaluable"},
            "rois": {"frontal": region, "temporoparietal": region},
            "vias": {"dorsal": region, "ventral": region},
        }
        texto = redactar(self.datos, {}, [self.corrida])
        self.assertIn("Frontal — no evaluable", texto)
        self.assertIn("Vía dorsal — no evaluable", texto)
        self.assertNotIn("+0.72", texto)
        self.assertNotIn("Dominancia", texto)

    def test_reposo_sin_glm_ni_entrenamiento(self):
        self.mapa.update(nombre="Red motora", fuente="reposo", umbral=3.29)
        self.datos["reposo"] = [{"serie": "Reposo", "volumenes_usados": 94, "gl": 67}]
        for r in ({"serie": "Reposo", "resumen": {}},
                  {"serie": "Reposo", "resumen": {}, "dominio": "reposo"}):
            with self.subTest(corrida=r):
                texto = redactar(self.datos, {}, [r])
                self.assertIn("z > 3.290", texto)
                self.assertIn("conectividad", texto)
                self.assertIn("67 grados de libertad efectivos", texto)
                self.assertNotIn("ARMA", texto)
                self.assertNotIn("entrenamiento", texto)
                self.assertNotIn("desempeño", texto)

    def test_umbrales_protocolos_y_correcciones_por_corrida(self):
        otra = {"serie": "Lenguaje", "dominio": "lenguaje",
                "resumen": {"TR": 2, "blur_mm": 5, "distorsion": {"corregida": True}}}
        self.datos["mapas"].append({"nombre": "Verbos", "umbral": 3.41})
        texto = redactar(self.datos, {}, [self.corrida, otra])
        for parte in ("TR 1.25 s", "TR 2 s", "3 mm FWHM", "5 mm FWHM", "t > 3.390", "t > 3.410",
                      "sin corrección por comparaciones múltiples en esta capa", "distorsión del EPI en Motor · dedos."):
            self.assertIn(parte, texto)

    def test_no_concluir_si_una_corrida_no_es_interpretable(self):
        self.datos["motor"] = [{"nombre": "Dedos", "t": 4.1, "vol_mm3": 368, "hemisferio": "derecho"}]
        for fallo in ({"desempeno": {"hizo_tarea": "no"}}, {"sincronia": {"detenida": True}},
                      {"revision_pulsos": {"estado": "no cumple", "detalle": "simulación"}},
                      {"resumen": {"semaforo": "rojo"}}, {"resumen": {"flip": "DO_FLIP"}}):
            with self.subTest(fallo=fallo):
                texto = redactar(self.datos, {}, [{**self.corrida, **fallo}])
                self.assertIn("Se omite la síntesis automática", texto)
                self.assertNotIn("Pico de", texto)

    def test_simulacion_identificada(self):
        bisturi = {"lesion": {"simulada": True, "vol_ml": 3.1},
                   "estructuras": [{"nombre": "Dedos", "dist_mm": 4.8}]}
        texto = redactar(self.datos, {}, [self.corrida], bisturi)
        self.assertIn("LESIÓN SIMULADA", texto)
        self.assertIn("4.8 mm", texto)
        self.assertIn("centros de vóxeles", texto)
        self.assertNotIn("zona perilesional de 15 mm", texto)


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("nibabel", "numpy", "scipy")),
                     "Las pruebas con NIfTI requieren el entorno de procesamiento de DIPY")
class TestBisturi(unittest.TestCase):
    def setUp(self):
        import nibabel as nib
        import numpy as np
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.tmp = Path(temporal.name)
        self.forma = (8, 7, 5)
        self.afin = np.diag([2., 2., 2., 1.])

        def guardar(nombre, array):
            ruta = self.tmp / f"{nombre}.nii.gz"
            nib.save(nib.Nifti1Image(array.astype(np.float32), self.afin), ruta)
            return str(ruta)

        self.guardar = guardar
        self.anat = guardar("t1", np.arange(1, np.prod(self.forma) + 1).reshape(self.forma))
        self.lesion = np.zeros(self.forma)
        self.lesion[2, 4, 2] = 1
        self.ruta_lesion = guardar("lesion", self.lesion)
        par = np.ones(self.forma)
        par[2:4, 4, 2] = 0
        self.par = guardar("fast", par)

    def ejecutar(self, archivo, *args):
        script = Path(__file__).resolve().parents[1] / "pipeline" / archivo
        r = subprocess.run([sys.executable, "-B", str(script), *args], text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def bisturi(self, mapa, *args):
        datos = {"mapas": [{"nombre": "Dedos", "lab": "dedos", "dominio": "motor", "umbral": 3.3, "par": mapa}]}
        entrada = self.tmp / "entradas.json"
        entrada.write_text(json.dumps(datos))
        self.ejecutar("p6_bisturi.py", "--anat", self.anat, "--parenquima", self.par, "--entradas", str(entrada),
                      "--salida", str(self.tmp), "--umbral", "5", *args)
        return json.loads((self.tmp / "bisturi.json").read_text())

    def test_conservar_senal_perilesional_rescatada_y_umbral_por_mapa(self):
        import numpy as np
        t = np.zeros(self.forma)
        t[3, 4, 2] = 4
        recorte = str(self.tmp / "recorte.nii.gz")
        self.ejecutar("enmascarar.py", "--tmap", self.guardar("mapa", t), "--mascara", self.par,
                      "--salida", recorte, "--lesion", self.ruta_lesion, "--cerebro", self.anat)
        resultado = self.bisturi(recorte, "--lesion", self.ruta_lesion)
        self.assertEqual(len(resultado["estructuras"]), 1)
        self.assertEqual(resultado["estructuras"][0]["dist_mm"], 2.0)
        self.assertAlmostEqual(resultado["estructuras"][0]["vol_ml"], 0.008)
        self.assertEqual(resultado["estructuras"][0]["contacto_ml"], 0.0)

    def test_superposicion_con_la_mascara(self):
        resultado = self.bisturi(self.guardar("mapa", self.lesion * 4), "--lesion", self.ruta_lesion)
        self.assertEqual(resultado["estructuras"][0]["dist_mm"], 0.0)
        self.assertAlmostEqual(resultado["estructuras"][0]["contacto_ml"], 0.008)

    def test_mapa_vacio_con_y_sin_mascara(self):
        for opciones in ([], ["--lesion", self.ruta_lesion]):
            with self.subTest(opciones=opciones):
                resultado = self.bisturi(self.guardar("mapa", self.lesion * 2.5), *opciones)
                self.assertEqual(resultado["estructuras"], [])
                self.assertEqual(bool(resultado["lesion"]), bool(opciones))

    def test_reporte_sin_lesion_con_dos_umbrales_distintos(self):
        import numpy as np
        t = np.zeros(self.forma)
        t[5, 4, 2] = 3.4
        self.bisturi(self.guardar("mapa", t))
        entrada = self.tmp / "entradas.json"
        datos = json.loads(entrada.read_text())
        datos["mapas"][0]["serie"] = "Mano"
        datos["mapas"].append(dict(datos["mapas"][0], serie="Pie", nombre="Pie", lab="pie", umbral=3.5))
        datos["resumenes"] = [{"serie": serie, "dominio": "motor", "resumen": {
            "movimiento_medio_mm": 0.1, "tsnr": 40, "fraccion_censurada": 0.05}}
            for serie in ["Mano", "Pie"]]
        entrada.write_text(json.dumps(datos))
        manifiesto = self.tmp / "caso.json"
        manifiesto.write_text("{}")
        self.ejecutar("p5_reporte.py", "--anat", self.anat, "--parenquima", self.par, "--entradas", str(entrada),
                      "--salida", str(self.tmp / "informe"), "--bisturi", str(self.tmp),
                      "--manifiesto", str(manifiesto), "--umbral", "5")
        salida = json.loads((self.tmp / "informe" / "datos" / "resumen.json").read_text())
        self.assertEqual([m["vol_mm3"] for m in salida["mapas"]], [8, 0])
        self.assertEqual([m["nombre"] for m in salida["motor"]], ["Dedos"])
        self.assertIn("Pico de Dedos", salida["estructurado"])
        self.assertNotIn("Pico de Pie", salida["estructurado"])


if __name__ == "__main__":
    unittest.main()
