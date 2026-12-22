"""Ensayos con un fantoma numérico. ELOCUENTE_PRUEBA_BRASEG=1 usa los dos modelos locales."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import nibabel as nib
import numpy as np

from pipeline import tumor_multimodal as t


class TumorMultimodal(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)
        self.salida = self.raiz / "lesion"
        self.salida.mkdir()
        self.afin = np.diag([2., 2., 2., 1.])
        self.afin[:3, -1] = [-64, -64, -64]
        self.rutas = {}
        rng = np.random.default_rng(182)
        x, y, z = np.indices((68, 64, 62)) - 32
        self.cerebro = x * x + y * y + z * z < 30 ** 2
        foco = (x - 12) ** 2 + (y + 5) ** 2 + z * z < 102
        for nombre, cambio in zip(("t1", "t1c", "t2", "flair"), (-100, 70, 240, 300)):
            datos = 400 + 12 * rng.normal(size=x.shape) + np.sin(x * y / 80) * 100
            self._guardar(nombre, (datos + cambio * foco) * self.cerebro)
        self._guardar("cerebro", self.cerebro)
        self.ref = nib.load(self.rutas["t1"])

    def _guardar(self, nombre, datos, afin=None):
        img = nib.Nifti1Image(np.asarray(datos, dtype=np.float32), self.afin if afin is None else afin)
        img.header.set_xyzt_units("mm")
        img.header["descrip"] = "SINTETICO_NO_COPIAR"
        self.rutas[nombre] = self.raiz / (nombre + ".nii.gz")
        nib.save(img, self.rutas[nombre])

    def test_seleccion_auto_cpu_y_cuda_obligatoria(self):
        torch = Mock()
        for modo, disponible, esperado in [
                ("auto", True, "cuda"), ("auto", False, "cpu"),
                ("cpu", True, "cpu"), ("cuda", True, "cuda"),
                ("cuda", False, None), ("desconocido", True, None)]:
            with self.subTest(modo=modo, disponible=disponible), patch.dict(os.environ, SUITE_DISPOSITIVO=modo):
                torch.cuda.is_available.return_value = disponible
                if esperado:
                    self.assertEqual(t._dispositivo(torch), esperado)
                else:
                    with self.assertRaises(t._Bloqueo):
                        t._dispositivo(torch)

    def test_error_consultando_controlador_permite_reintentar_cpu(self):
        torch = Mock()
        torch.cuda.is_available.side_effect = RuntimeError("fallo del controlador")
        with patch.dict(os.environ, SUITE_DISPOSITIVO="auto"), self.assertRaises(t._FalloCUDA):
            t._dispositivo(torch)
        with patch.dict(os.environ, SUITE_DISPOSITIVO="cpu"):
            self.assertEqual(t._dispositivo(torch), "cpu")
        torch.cuda.is_available.assert_called_once()

    def test_auto_reinicia_en_cpu_solo_si_falla_cuda_y_comparte_plazo(self):
        intentos = []
        def simular(args, **kwargs):
            env = kwargs["env"]
            intentos.append((env["SUITE_DISPOSITIVO"], kwargs["timeout"]))
            if len(intentos) == 1:
                return subprocess.CompletedProcess(args, t._SALIDA_CUDA)
            self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "")
            pred = np.zeros(self.ref.shape, np.uint8)
            pred[31, 31, 31] = 1
            t._exportar(pred, self.ref, self.cerebro, t.PREVIO, "cpu", Path(args[4]), prediccion_s=.5)
            return subprocess.CompletedProcess(args, 0)

        with patch.dict(os.environ, SUITE_PY_BRASEG=sys.executable, SUITE_DISPOSITIVO="auto"), \
                patch.object(t.subprocess, "run", side_effect=simular), \
                patch.object(t.time, "perf_counter", side_effect=[0., .1, 2., 3.]):
            r = t.segmentar(**self.rutas, salida=self.salida, indicacion=t.PREVIO, timeout=10)
        self.assertEqual(intentos, [("auto", 9.9), ("cpu", 8.)])
        self.assertTrue(r["reintento_cpu"])
        self.assertEqual((r["dispositivo"], r["segundos"], r["prediccion_s"]), ("cpu", 3., .5))
        self.assertEqual(r, json.loads((self.salida/"lesion.json").read_text()))

    def test_cuda_estricto_y_errores_no_cuda_no_reintentan(self):
        for modo, salida in [("cuda", t._SALIDA_CUDA), ("auto", 1), ("cpu", 1)]:
            with patch.dict(os.environ, SUITE_PY_BRASEG=sys.executable, SUITE_DISPOSITIVO=modo), \
                    patch.object(t.subprocess, "run", return_value=subprocess.CompletedProcess([], salida)) as sub:
                r = t.segmentar(**self.rutas, salida=self.salida, indicacion=t.PREVIO)
                self.assertEqual(r["estado"], "bloqueado")
                sub.assert_called_once()
                self.assertFalse(list(self.salida.iterdir()))

    def test_orden_canales_y_ejes_distintos(self):
        for indicacion, orden in [(t.PREVIO, ["t1", "t1c", "t2", "flair"]),
                                  (t.TRATADO, ["t1c", "t1", "flair", "t2"])]:
            ref, mascara, matriz, escala = t._cargar(self.rutas, t.MODELOS[indicacion]["canales"])
            self.assertEqual(escala, (2, 2, 2))
            self.assertEqual(matriz.shape, (4, 62, 64, 68))
            np.testing.assert_array_equal(mascara, self.cerebro)
            for i, serie in enumerate(orden):
                np.testing.assert_array_equal(matriz[i].T, nib.load(self.rutas[serie]).get_fdata())

    def test_bloqueo_de_serie_duplicada(self):
        self.rutas["t2"] = self.rutas["t1c"]
        with self.assertRaises(t._Bloqueo):
            t._cargar(self.rutas, t.MODELOS[t.PREVIO]["canales"])

    def test_bloqueo_de_serie_desplazada(self):
        afin = self.afin.copy()
        afin[0, 3] += 2
        self._guardar("flair", self.cerebro, afin)
        with self.assertRaises(t._Bloqueo):
            t._cargar(self.rutas, t.MODELOS[t.PREVIO]["canales"])

    def test_sin_perfil_explicito_no_infiere(self):
        with patch.object(t.subprocess, "run") as sub:
            for perfil in ("tumor", "", None, "mav"):
                r = t.segmentar(**self.rutas, salida=self.salida, indicacion=perfil)
                self.assertEqual(r["estado"], "bloqueado")
            sub.assert_not_called()

    def test_sin_pesos_no_cambia_de_modelo(self):
        with patch.dict(os.environ, {"SUITE_BRASEG": str(self.raiz)}):
            with self.assertRaises(t._Bloqueo):
                t._pesos(t.MODELOS[t.PREVIO])

    def test_timeout_sin_rutas_ni_archivos_de_salida(self):
        with patch.dict(os.environ, {"SUITE_PY_BRASEG": sys.executable}), \
                patch.object(t.subprocess, "run", side_effect=subprocess.TimeoutExpired("SINTETICO_NO_COPIAR", 1)):
            r = t.segmentar(**self.rutas, salida=self.salida, indicacion=t.PREVIO, timeout=1)
        self.assertEqual(r["estado"], "bloqueado")
        self.assertNotIn("SINTETICO_NO_COPIAR", json.dumps(r))
        self.assertEqual(list(self.salida.iterdir()), [])

    def test_clases_y_volumen_con_cavidad_fuera_de_la_mascara(self):
        for perfil, originales in [(t.PREVIO, [1, 2, 4, 0]), (t.TRATADO, [1, 2, 3, 4])]:
            salida = self.salida / perfil
            salida.mkdir()
            pred = np.zeros(self.ref.shape, dtype=np.uint8)
            pred[31:35, 31, 31] = originales
            pred[0, 0, 0] = 1
            r = t._exportar(pred, self.ref, self.cerebro, perfil, "cpu", salida)
            self.assertEqual(r["lesion_ml"], .024)
            self.assertEqual(r["voxeles_excluidos_fuera_cerebro"], 1)
            if perfil == t.PREVIO:
                self.assertEqual([reg["nombre"] for reg in r["regiones"][:2]], ["Zona 1 · BAMF", "Zona 2 · BAMF"])
                self.assertIn("códigos opuestos", r["limitaciones"][0])
            else:
                self.assertEqual(r["regiones"][-1]["nombre"], "Cavidad de resección")
            lesion = nib.load(salida / "lesion.nii.gz")
            etiquetas = nib.load(salida / "subregiones.nii.gz")
            np.testing.assert_array_equal(lesion.affine, self.afin)
            np.testing.assert_array_equal(lesion.get_fdata()[31:35, 31, 31], [1, 1, 1, 0])
            np.testing.assert_array_equal(etiquetas.get_fdata()[31:35, 31, 31],
                                          [1, 2, 3, 4 if perfil == t.TRATADO else 0])
            self.assertFalse(bytes(lesion.header["descrip"]).strip(b"\x00"))
            self.assertNotIn(str(self.raiz), (salida / "lesion.json").read_text())

    def test_etiqueta_inesperada_y_cavidad_aislada(self):
        for perfil, valor in [(t.PREVIO, 3), (t.TRATADO, 4), (t.TRATADO, 9)]:
            pred = np.zeros(self.ref.shape, dtype=np.uint8)
            pred[30, 30, 30] = valor
            with self.assertRaises(t._Bloqueo):
                t._exportar(pred, self.ref, self.cerebro, perfil, "cpu", self.salida)
        self.assertEqual(list(self.salida.iterdir()), [])

    @unittest.skipUnless(os.environ.get("ELOCUENTE_PRUEBA_BRASEG") == "1", "Inferencia local optativa")
    def test_inferencia_real_sobre_fantoma(self):
        for perfil in t.MODELOS:
            salida = self.salida / perfil
            r = t.segmentar(**self.rutas, salida=salida, indicacion=perfil)
            self.assertEqual(r["estado"], "borrador", r["mensaje"])
            self.assertGreater(r["prediccion_s"], 0)
            self.assertGreater(r["segundos"], r["prediccion_s"])
            self.assertIn(r["dispositivo"], ("cpu", "cuda"))
            self.assertEqual(json.loads((salida / "lesion.json").read_text()), r)
            lesion = nib.load(salida / "lesion.nii.gz")
            etiquetas = nib.load(salida / "subregiones.nii.gz")
            np.testing.assert_array_equal(lesion.affine, self.afin)
            self.assertEqual(lesion.shape, self.ref.shape)
            self.assertEqual(lesion.header.get_xyzt_units()[0], "mm")
            np.testing.assert_array_equal(lesion.get_fdata(), np.isin(etiquetas.get_fdata(), [1, 2, 3]))
            self.assertFalse(np.any(lesion.get_fdata()[~self.cerebro]))


if __name__ == "__main__":
    unittest.main()
