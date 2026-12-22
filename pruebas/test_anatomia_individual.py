"""Pruebas sin datos clínicos. Para la prueba real usa ELOCUENTE_PRUEBA_ANATOMIA=1."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import nibabel as nib
import numpy as np

from pipeline import anatomia_individual as a


class Anatomia(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.raiz = Path(carpeta.name)
        self.salida = self.raiz / "anatomia"
        self.salida.mkdir()
        self.afin = np.diag([-1.5, 1.5, 1.5, 1.])
        self.afin[:3, 3] = [23, -23, -23]
        x, y, z = np.indices((32, 32, 32))
        self.mascara = ((x - 16)**2 + (y - 16)**2 + (z - 16)**2) < 12**2
        self.datos = (x + y + 30).astype(np.float32)
        self.im = nib.Nifti1Image(self.datos, self.afin)
        self.t1 = self.raiz / "t1.nii.gz"
        a._guardar(self.datos, self.im, self.t1)

    def test_auto_prioriza_synthstrip_y_conserva_intensidades(self):
        with patch.object(a, "_extraer", return_value=self.mascara) as f:
            info = a.preparar(self.t1, self.salida)
        self.assertEqual(info["metodo"], "synthstrip")
        self.assertEqual(f.call_count, 1)
        brain = nib.load(self.salida / "brain.nii.gz")
        np.testing.assert_array_equal(brain.get_fdata(), self.datos * self.mascara)
        np.testing.assert_allclose(brain.affine, self.afin)
        self.assertEqual(brain.header.get_xyzt_units()[0], "mm")
        self.assertEqual(json.loads((self.salida / "anatomia.json").read_text()), info)
        self.assertNotIn(str(self.raiz), json.dumps(info))

    def test_alternativas_explicitas_y_aviso_sin_rutas(self):
        with patch.object(a, "_extraer", side_effect=[OSError(str(self.t1)), self.mascara]) as f:
            info = a.preparar(self.t1, self.salida)
        self.assertEqual([c.args[0] for c in f.call_args_list], ["synthstrip", "hdbet"])
        self.assertEqual(info["metodo"], "hdbet")
        self.assertIn("SynthStrip", info["avisos"][0])
        self.assertNotIn(str(self.t1), json.dumps(info))
        with patch.object(a, "_extraer", side_effect=OSError()) as f:
            with self.assertRaises(OSError):
                a.preparar(self.t1, self.salida, metodo="synthstrip")
        self.assertEqual(f.call_count, 1)

    def test_comparacion_no_sustituye_la_mascara_principal(self):
        menor = self.mascara.copy()
        menor[:16] = False
        with patch.object(a, "_extraer", side_effect=[self.mascara, menor]):
            info = a.preparar(self.t1, self.salida, comparar=True)
        self.assertAlmostEqual(info["dice_synthstrip_hdbet"], 2 * menor.sum() / (menor.sum() + self.mascara.sum()))
        np.testing.assert_array_equal(a._leer_mascara(self.salida / "brain_mask.nii.gz", self.im), self.mascara)

    def test_auto_reintenta_en_cpu_sin_reutilizar_resultados_cuda(self):
        def simular(cmd, temp, limite, **env):
            self.assertEqual(cmd[4], "hdbet")
            if cmd[5] == "auto":
                (temp / "intento_cuda").touch()
                (temp / "dispositivo").write_text("cuda")
                a._guardar((~self.mascara).astype(np.uint8), self.im, temp / "mascara.nii.gz")
                raise subprocess.CalledProcessError(1, cmd)
            self.assertEqual(cmd[5], "cpu")
            self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "")
            self.assertFalse((temp / "mascara.nii.gz").exists())
            (temp / "dispositivo").write_text("cpu")
            a._guardar(self.mascara.astype(np.uint8), self.im, temp / "mascara.nii.gz")

        with patch.dict(os.environ, SUITE_DISPOSITIVO="auto"), \
                patch.object(a, "_ejecutar", side_effect=simular) as ejecutar, \
                patch.object(a.time, "perf_counter", side_effect=[5., 8.125]):
            r = a.preparar(self.t1, self.salida, metodo="hdbet")
        self.assertEqual(ejecutar.call_count, 2)
        self.assertEqual(r["ejecucion"]["hdbet"], {"dispositivo": "cpu", "segundos": 3.125, "reintento_cpu": True})
        self.assertEqual(json.loads((self.salida / "anatomia.json").read_text()), r)
        self.assertNotIn(str(self.raiz), json.dumps(r))
        np.testing.assert_array_equal(a._leer_mascara(self.salida / "brain_mask.nii.gz", self.im), self.mascara)

    def test_cuda_estricta_impide_cpu_y_bet_automaticos(self):
        def simular(cmd, temp, limite, **env):
            self.assertEqual(cmd[5], "cuda")
            (temp / "intento_cuda").touch()
            raise subprocess.CalledProcessError(1, cmd)

        with patch.dict(os.environ, SUITE_DISPOSITIVO="cuda"), patch.object(a, "_ejecutar", side_effect=simular) as f:
            with self.assertRaises(ValueError):
                a.preparar(self.t1, self.salida)
        self.assertEqual([c.args[0][4] for c in f.call_args_list], ["synthstrip", "hdbet"])
        self.assertFalse((self.salida / "anatomia.json").exists())

    def test_reintento_comparte_el_limite_del_modelo(self):
        def simular(cmd, temp, limite, **env):
            (temp / "intento_cuda").touch()
            raise subprocess.TimeoutExpired(cmd, limite)

        with patch.object(a, "_ejecutar", side_effect=simular) as f, \
                patch.object(a.time, "monotonic", side_effect=[1., 2., 6.]):
            with self.assertRaises(subprocess.TimeoutExpired):
                a._modelo("hdbet", sys.executable, self.t1, self.raiz, "auto", 5)
        f.assert_called_once()
        self.assertEqual(f.call_args.args[2], 4.)

    def test_cuda_estricta_exige_confirmacion_de_la_red(self):
        for marca in (None, "cpu", "cuda"):
            def simular(cmd, temp, limite, **env):
                if marca is not None:
                    (temp / "dispositivo").write_text(marca)
                a._guardar(self.mascara.astype(np.uint8), self.im, temp / "mascara.nii.gz")

            with patch.dict(os.environ, SUITE_DISPOSITIVO="cuda"), patch.object(a, "_ejecutar", side_effect=simular):
                if marca == "cuda":
                    r = a.preparar(self.t1, self.salida, metodo="synthstrip")
                    self.assertEqual(r["ejecucion"]["synthstrip"]["dispositivo"], "cuda")
                    self.assertFalse(r["ejecucion"]["synthstrip"]["reintento_cpu"])
                else:
                    with self.assertRaises((OSError, RuntimeError)):
                        a.preparar(self.t1, self.salida, metodo="synthstrip")
                    self.assertFalse((self.salida / "anatomia.json").exists())

    def test_bet_explicito_siempre_en_cpu_y_corteza_estricta(self):
        def simular(cmd, temp, limite, **env):
            self.assertEqual(Path(cmd[0]).name, "bet")
            a._guardar(self.mascara.astype(np.uint8), self.im, temp / "bet_mask.nii.gz")

        with patch.dict(os.environ, SUITE_DISPOSITIVO="cuda"), patch.object(a, "_ejecutar", side_effect=simular):
            with patch.object(a, "_corteza", side_effect=RuntimeError()), self.assertRaises(RuntimeError):
                a.preparar(self.t1, self.salida, metodo="bet", corteza=True)
            r = a.preparar(self.t1, self.salida, metodo="bet")
        self.assertEqual(r["ejecucion"]["bet"]["dispositivo"], "cpu")
        self.assertFalse(r["ejecucion"]["bet"]["reintento_cpu"])

    def test_verifica_la_convolucion_y_pasa_cuda_a_los_programas(self):
        # No basta simular la disponibilidad de CUDA. La salida de la capa debe estar allí.
        class Conv:
            pass
        torch = Mock()
        torch.cuda.is_available.return_value = True
        torch.nn.Conv2d = torch.nn.Conv3d = Conv
        salida = SimpleNamespace(device=SimpleNamespace(type="cpu"))
        def simular(*args, **kwargs):
            verificar = torch.nn.modules.module.register_module_forward_hook.call_args.args[0]
            with self.assertRaises(RuntimeError):
                verificar(Conv(), (), salida)
            self.assertFalse((self.raiz / "dispositivo").exists())
            verificar(Conv(), (), SimpleNamespace(device=SimpleNamespace(type="cuda")))

        with patch.dict(sys.modules, torch=torch), patch.object(sys, "path", sys.path.copy()), \
                patch.object(sys, "argv", []), patch.dict(os.environ, TMPDIR=str(self.raiz),
                    FREESURFER_HOME=str(self.raiz), SUITE_TORCH_SITE=str(self.raiz / "sin_extra")), \
                patch("runpy.run_path", side_effect=simular), patch("runpy.run_module"):
            a._inferir("synthstrip", "auto", str(self.t1))
            self.assertIn("-g", sys.argv)
            torch.cuda.synchronize.assert_called_once_with()
            self.assertEqual((self.raiz / "dispositivo").read_text(), "cuda")
            a._inferir("fastsurfer", "cuda", str(self.t1))
            for bandera in ("--device", "--viewagg_device"):
                self.assertEqual(sys.argv[sys.argv.index(bandera) + 1], "cuda")

    def test_cpu_forzada_no_consulta_cuda_y_modo_invalido_se_rechaza(self):
        torch = Mock()
        with patch.dict(sys.modules, torch=torch), patch.object(sys, "path", sys.path.copy()), \
                patch.object(sys, "argv", []), patch.dict(os.environ, TMPDIR=str(self.raiz)), patch("runpy.run_module"):
            a._inferir("fastsurfer", "cpu", str(self.t1))
            torch.cuda.is_available.assert_not_called()
            for bandera in ("--device", "--viewagg_device"):
                self.assertEqual(sys.argv[sys.argv.index(bandera) + 1], "cpu")
            torch.cuda.is_available.side_effect = RuntimeError()
            with self.assertRaises(RuntimeError):
                a._inferir("fastsurfer", "auto", str(self.t1))
            self.assertTrue((self.raiz / "intento_cuda").is_file())
        with patch.dict(os.environ, SUITE_DISPOSITIVO="otra"), self.assertRaises(ValueError):
            a.preparar(self.t1, self.salida)

    def test_no_admite_mascara_desplazada_ni_vacia(self):
        otra = self.afin.copy()
        otra[0, 3] += 1
        ruta = self.raiz / "control.nii.gz"
        nib.save(nib.Nifti1Image(self.mascara.astype(np.uint8), otra), ruta)
        with self.assertRaises(ValueError):
            a._leer_mascara(ruta, self.im)
        a._guardar(np.zeros(self.mascara.shape, np.uint8), self.im, self.raiz / "vacia.nii.gz")
        with self.assertRaises(ValueError):
            a._leer_mascara(self.raiz / "vacia.nii.gz", self.im)

    def test_remuestreo_dkt_en_coordenadas_de_escaner(self):
        d = np.zeros_like(self.datos, np.int16)
        d[10, 14, 16] = 2003
        d[21, 14, 16] = 1014
        d[15, 14, 16] = 2
        otra = self.afin.copy()
        otra[0, 3] += 1.5
        etiquetas, cobertura = a._etiquetas_corticales(nib.Nifti1Image(d, otra), self.im, self.mascara)
        self.assertEqual(etiquetas[9, 14, 16], 2003)
        self.assertEqual(etiquetas[20, 14, 16], 1014)
        self.assertEqual(np.count_nonzero(etiquetas), 2)
        self.assertEqual(cobertura, 1)
        with self.assertRaises(ValueError):
            a._etiquetas_corticales(nib.Nifti1Image(d, otra), self.im, ~self.mascara)

    def test_sin_corteza_fast_respaldo_de_intensidad(self):
        with patch.object(a, "_extraer", return_value=self.mascara), patch.object(a, "_corteza", side_effect=OSError()):
            info = a.preparar(self.t1, self.salida, corteza=True)
        self.assertEqual(info["superficie"], "intensidad")
        self.assertTrue(info["avisos"])
        self.assertFalse((self.salida / "corteza.nii.gz").exists())

    def escena(self, metodo="brats"):
        from pipeline import escena_cerebral as e
        a._guardar(self.datos * self.mascara, self.im, self.salida / "brain.nii.gz")
        (self.salida / "lesion/origen.json").write_text(json.dumps({"metodo": metodo}))
        return e.exportar_escena(self.salida, "previa")

    def subregiones(self, fuera=False, tratado=True):
        m = np.zeros_like(self.mascara, np.uint8)
        for i in range(1, 5 if tratado else 4):
            m[10+i:11+i, 12:16, 11:15] = i
        (self.salida / "lesion").mkdir()
        (self.salida / "lesion/lesion.json").write_text(json.dumps({
            "indicacion": "glioma_adulto_tratado" if tratado else "glioma_adulto_previo"}))
        a._guardar(((m >= 1) & (m <= 3)).astype(np.uint8), self.im, self.salida / "lesion/lesion.nii.gz")
        if fuera:
            m[0, 0, 0] = 3
        a._guardar(m, self.im, self.salida / "lesion/subregiones.nii.gz")

    @unittest.skipUnless(importlib.util.find_spec("vtk"), "Usa el entorno VTK de la suite")
    def test_capas_corticales_subregiones_y_cavidad_ajena_a_mascara(self):
        (self.salida / "anatomia.json").write_text(json.dumps({
            "metodo": "synthstrip", "superficie": "fastsurfer", "dice_synthstrip_hdbet": .875}))
        x = np.indices(self.mascara.shape)[0]
        dkt = (np.where(x < 16, 2003, 1003) * self.mascara).astype(np.int16)
        a._guardar(dkt, self.im, self.salida / "corteza.nii.gz")
        self.subregiones()
        escena = self.escena()
        cerebro, lesion, *sub = escena["capas"]
        self.assertEqual(cerebro["nombre"], "Corteza individual · DKT")
        self.assertIn("0.875", cerebro["fuente"])
        self.assertIn("BraTS", lesion["nombre"])
        self.assertEqual([c["codigo"] for c in sub], [1, 2, 3, 4])
        self.assertTrue(all(c["tipo"] == "subregion" for c in sub))
        self.assertIn("fuera de la máscara", sub[-1]["alineacion"])
        self.assertAlmostEqual(sub[-1]["volumen_ml"], 16 * 1.5**3 / 1000)
        self.assertNotIn("p8", " ".join(escena["avisos"]))

    @unittest.skipUnless(importlib.util.find_spec("vtk"), "Usa el entorno VTK de la suite")
    def test_bamf_no_atribuye_edema_ni_nucleo(self):
        self.subregiones(tratado=False)
        sub = self.escena()["capas"][2:]
        self.assertEqual([c["nombre"] for c in sub], ["Zona 1 · BAMF", "Zona 2 · BAMF", "Componente con realce"])

    @unittest.skipUnless(importlib.util.find_spec("vtk"), "Usa el entorno VTK de la suite")
    def test_capa_incoherente_omitida_y_origen_desconocido_no_se_expone(self):
        self.subregiones(fuera=True)
        escena = self.escena("editada")
        self.assertEqual([c["tipo"] for c in escena["capas"]], ["cerebro", "lesion"])
        self.assertTrue(any("Subregiones omitidas" in aviso for aviso in escena["avisos"]))
        self.assertNotIn("NO_EXPORTAR", json.dumps(self.escena("NO_EXPORTAR")))

    @unittest.skipUnless(importlib.util.find_spec("vtk"), "Usa el entorno VTK de la suite")
    def test_previa_registrada_en_reporte_sin_confundir_con_simulacion(self):
        from pipeline import escena_cerebral as e
        a._guardar(self.datos * self.mascara, self.im, self.salida / "anat.nii.gz")
        self.subregiones()
        (self.salida / "resumen.json").write_text(json.dumps({
            "bisturi": {"lesion": True, "origen": "previa_registrada_revisada"}}))
        for simulada in (False, True):
            (self.salida / "bisturi.json").write_text(json.dumps({
                "lesion": {"archivo": "lesion/lesion.nii.gz", "simulada": simulada}}))
            escena = e.exportar_escena(self.salida, "reporte")
            lesion = escena["capas"][1]
            if simulada:
                self.assertIn("simulada", lesion["nombre"])
                self.assertNotIn("operador", lesion["fuente"])
            else:
                self.assertEqual(lesion["nombre"], "Máscara previa registrada y revisada")
                self.assertIn("operador", lesion["fuente"])

    @unittest.skipUnless(os.getenv("ELOCUENTE_PRUEBA_ANATOMIA") == "1", "Integración de modelos locales opcional")
    def test_integracion_sobre_mni_de_fsl(self):
        base = a._ruta("SUITE_FSL", "~/fsl") / "data/standard"
        info = a.preparar(base / "MNI152_T1_2mm.nii.gz", self.salida, comparar=True,
                          corteza=True, t1_original=base / "MNI152_T1_1mm.nii.gz")
        self.assertEqual(info["metodo"], "synthstrip")
        self.assertEqual(info["superficie"], "fastsurfer")
        self.assertIsNotNone(info["dice_synthstrip_hdbet"])
        self.assertEqual(info["avisos"], [])


if __name__ == "__main__":
    unittest.main()
