"""Pruebas numéricas de conectividad de semilla en series con censura."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from pipeline import p7_reposo as reposo


class TestCensura(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.d = Path(temporal.name)
        (self.d / "afni").mkdir()
        self.f = self.d / "afni" / "censor_reposo_combined_2.1D"
        self.resumen = {"volumenes": 5, "volumenes_censurados": 1}

    def test_soporta_zero_y_kill_sin_perder_los_indices(self):
        conservar = np.array([True, True, False, True, True])
        np.savetxt(self.f, conservar, fmt="%d")
        for n_errts in (4, 5):
            np.testing.assert_array_equal(reposo.leer_censura(self.d, self.resumen, n_errts), conservar)

    def test_censura_no_verificable(self):
        with self.assertRaisesRegex(ValueError, "Falta la censura"):
            reposo.leer_censura(self.d, self.resumen, 5)
        for indicadores, n in (([1, 0, 1, 1], 5), ([1, 0, 1, 1, 1], 3),
                               ([1, 0, np.nan, 1, 1], 5), ([1, 0, 0, 1, 1], 5)):
            np.savetxt(self.f, indicadores)
            with self.subTest(indicadores=indicadores, n=n), self.assertRaises(ValueError):
                reposo.leer_censura(self.d, self.resumen, n)

    @unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("nibabel", "scipy")),
                         "La prueba con imágenes requiere nibabel y scipy")
    def test_mapas_con_censura_y_atlas_sintetico(self):
        """La única operación simulada de la etapa de mapas es el registro FSL identidad."""
        import nibabel as nib

        forma = (10, 8, 5)
        afin = np.eye(4)
        n = 150
        ts = np.random.default_rng(22).normal(size=(*forma, n)).astype(np.float32)
        conservar = np.ones(n, bool)
        conservar[[3, 24, 25, 104, 134]] = False
        np.savetxt(self.f, conservar, fmt="%d")
        resumen = {"volumenes": n, "volumenes_censurados": 5, "gl": 100}
        (self.d / "resumen.json").write_text(json.dumps(resumen))
        ref = str(self.d / "mascara.nii.gz")
        nib.save(nib.Nifti1Image(np.ones(forma, np.uint8), afin), ref)
        puntos = [(x, y, 2) for x in (1, 5, 8) for y in (1, 6)]
        centros = dict(zip(reposo.SEMILLAS, puntos))
        args = SimpleNamespace(dir=str(self.d), salida=str(self.d / "mapas"), mni2t1="identidad", anat=ref)

        def identidad(cmd):
            tokens = cmd.split()
            shutil.copyfile(tokens[tokens.index("-i") + 1], tokens[tokens.index("-o") + 1] + ".nii.gz")

        atlas = SimpleNamespace(MNI=ref, HO=ref, ROIS={"frontal": [1]}, sh=identidad)
        salidas = []
        with patch.dict(sys.modules, {"p2_lateralidad": atlas}), patch.object(sys, "path", list(sys.path)), \
                patch.object(reposo, "SEMILLAS", centros), patch.object(reposo, "RADIO", 1.01), \
                contextlib.redirect_stdout(io.StringIO()):
            for datos in (ts * conservar, ts[..., conservar]):
                nib.save(nib.Nifti1Image(datos, afin), self.d / "errts.nii.gz")
                reposo.mapas(args)
                resultado = json.loads((self.d / "mapas" / "reposo.json").read_text())
                self.assertEqual(resultado["volumenes_usados"], n - 5)
                self.assertEqual(resultado["acf"]["pares_por_desfase_tr"][0], 140)
                z = nib.load(resultado["redes"]["motor"]["ruta"]).get_fdata()
                self.assertTrue(np.isfinite(z).all())
                salidas.append(z)
        np.testing.assert_allclose(*salidas)
        ijk = np.indices(forma).reshape(3, -1).T
        medias = [ts[(np.linalg.norm(ijk - p, axis=1) <= 1.01).reshape(forma)].mean(0)[conservar]
                  for p in puntos[:2]]
        semilla = np.mean([(x - x.mean()) / x.std() for x in medias], axis=0)
        r = np.corrcoef(ts[0, 0, 0, conservar], semilla)[0, 1]
        self.assertAlmostEqual(z[0, 0, 0], np.arctanh(r) * np.sqrt(resultado["gl"] - 3), places=5)


class TestSeries(unittest.TestCase):
    def test_un_hueco_no_acorta_un_desfase(self):
        z = np.array([[1., 1., -1., -1.]])
        acf, pares = reposo.acf_con_censura(z, [1, 1, 0, 1, 1], 4)
        np.testing.assert_array_equal(pares, [2, 1, 2, 1])
        np.testing.assert_allclose(acf[0], [1, -1, -1, -1])
        self.assertNotAlmostEqual(acf[0, 0], np.mean(z[0, :-1] * z[0, 1:]))

    def test_sin_huecos_equivale_a_la_media_de_productos(self):
        z = np.random.default_rng(14).normal(size=(6, 80))
        z = (z - z.mean(axis=1, keepdims=True)) / z.std(axis=1, keepdims=True)
        acf, pares = reposo.acf_con_censura(z, np.ones(80, bool), 20)
        np.testing.assert_array_equal(pares, 80 - np.arange(1, 21))
        for k in range(1, 21):
            np.testing.assert_allclose(acf[:, k-1], (z[:, :-k] * z[:, k:]).mean(axis=1))

    def test_pondera_pares_y_omite_desfases_sin_soporte(self):
        z = np.repeat([1., -1.], 10)
        neff, info = reposo.muestras_efectivas(z[None, :], {"red": z}, np.arange(40) % 2 == 0)
        self.assertEqual(info["pares_por_desfase_tr"], [0, 19, 0, 18, 0])
        self.assertEqual(info["ultimo_desfase_usado_tr"]["red"], 4)
        esperado = 20 / (1 + 2 * (19 * (17/19)**2 + 18 * (14/18)**2) / 20)
        self.assertAlmostEqual(neff["red"], esperado)

    def test_semillas_con_escalas_distintas(self):
        a, b = np.random.default_rng(26).normal(size=(2, 100))
        s = reposo.serie_red([a, b])
        s2 = reposo.serie_red([a * 12 + 5, b / 8 - 12])
        np.testing.assert_allclose(s, s2)
        self.assertAlmostEqual(s.mean(), 0)
        self.assertAlmostEqual(s.std(), 1)

    def test_rechazar_semillas_sin_variacion_o_no_finitas(self):
        a = np.arange(5.)
        for b in (a * 0, -a, a * np.nan):
            with self.subTest(b=b), self.assertRaises(ValueError):
                reposo.serie_red([a, b])


if __name__ == "__main__":
    unittest.main()
