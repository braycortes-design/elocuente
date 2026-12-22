"""Geometría sintética y datos públicos; no consulta casos clínicos.

ELOCUENTE_PRUEBA_ESCENA_DEMO=1 activa también la exportación del demo real.
Ejecutar con el entorno de gráficos de la suite (VTK y nibabel).
"""

import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import nibabel as nib
import numpy as np

from pipeline import escena_cerebral as e


class Escena(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory(prefix="elocuente_prueba_escena_")
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)
        self.afin = np.diag([1.5, 1.5, 1.5, 1.])
        self.afin[:3, 3] = [13, -30, 47]
        self.xyz = np.indices((32, 32, 32))
        esfera = ((self.xyz - 15.5) ** 2).sum(axis=0) < 12 ** 2
        self.t1 = np.where(esfera, 100 + self.xyz[1] * 3 + self.xyz[2], 0).astype(np.float32)

    def guardar(self, nombre, datos, afin=None, unidad="mm"):
        p = self.raiz / nombre
        p.parent.mkdir(parents=True, exist_ok=True)
        img = nib.Nifti1Image(datos, self.afin if afin is None else afin)
        img.header.set_xyzt_units(unidad)
        nib.save(img, p)
        return p

    def resumen(self, **extra):
        r = {"anat": "anat.nii.gz", "umbral": 3.35, "mapas": [], "tractos": []}
        r.update(extra)
        (self.raiz / "resumen.json").write_text(json.dumps(r))
        return r

    def decodificar(self, capa):
        v = np.frombuffer(base64.b64decode(capa["vertices"], validate=True), dtype="<f4").reshape(-1, 3)
        f = np.frombuffer(base64.b64decode(capa["caras"], validate=True), dtype="<u4").reshape(-1, 3)
        self.assertTrue(np.isfinite(v).all())
        self.assertLess(int(f.max()), len(v))
        return v, f

    def test_normales_hacia_fuera_ambos_determinantes_y_coordenadas(self):
        mascara = (((self.xyz - 15.5) ** 2).sum(axis=0) < 10 ** 2).astype(np.float32)
        for signo in (1, -1):
            afin = self.afin.copy(); afin[0, 0] *= signo
            capa = e._isosuperficie(mascara, .5, afin)
            v, f = self.decodificar(capa)
            centro = nib.affines.apply_affine(afin, [15.5, 15.5, 15.5])
            self.assertTrue(np.allclose(v.mean(axis=0), centro, atol=1e-4))
            a, b, c = (v[f[:, i]].astype(float) - centro for i in range(3))
            volumen = np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6
            self.assertGreater(volumen, 0)
            normales = np.cross(b - a, c - a)
            radial = (a + b + c) / 3
            self.assertTrue(np.all(np.einsum("ij,ij->i", normales, radial) > 0))

    def test_umbral_estricto_y_foco_de_un_voxel_se_conservan(self):
        ref = nib.Nifti1Image(self.t1, self.afin)
        d = np.zeros(self.t1.shape, np.float32)
        d[8:11, 8:11, 8:11] = 4
        d[22, 22, 22] = 3.36
        d[15, 15, 15] = 3.35
        self.guardar("mapa.nii.gz", d)
        capa = e._volumen_capa(self.raiz, "mapa.nii.gz", ref, "fmri", "fmri_0", "Contraste", 3.35)
        self.assertEqual(capa["voxeles_sobre_umbral"], 28)
        self.assertEqual(capa["componentes_voxel"], 2)
        v, f = self.decodificar(capa)
        centro = nib.affines.apply_affine(self.afin, [22, 22, 22])
        self.assertGreaterEqual(np.count_nonzero(np.linalg.norm(v - centro, axis=1) < 1), 6)

    def test_rejilla_distinta_se_rechaza_sin_remuestreo(self):
        ref = nib.Nifti1Image(self.t1, self.afin)
        afin = self.afin.copy(); afin[0, 3] += 2
        self.guardar("mapa.nii.gz", np.ones(self.t1.shape, np.float32) * 4, afin)
        with self.assertRaises(e.CapaNoUtilizable) as error:
            e._volumen_capa(self.raiz, "mapa.nii.gz", ref, "fmri", "fmri_0", "Contraste", 3.35)
        self.assertEqual(error.exception.codigo, "rejilla")

    def test_reporte_no_filtra_identificadores_y_marca_simulada(self):
        self.guardar("anat.nii.gz", self.t1, unidad="unknown")
        lesion = np.zeros(self.t1.shape, np.uint8); lesion[10:13, 10:13, 10:13] = 1
        self.guardar("lesion.nii.gz", lesion)
        self.guardar("mapa.nii.gz", lesion.astype(np.float32) * 5)
        (self.raiz / "bisturi.json").write_text(json.dumps({"lesion": {"archivo": "lesion.nii.gz", "simulada": True, "nombre": "IDENTIFICADOR_NO_EXPORTAR"}}))
        self.resumen(caso="IDENTIFICADOR_NO_EXPORTAR", bisturi={"archivo": "bisturi.json", "lesion": True, "borrador": False},
                     mapas=[{"archivo": "mapa.nii.gz", "nombre": "IDENTIFICADOR_NO_EXPORTAR", "serie": "IDENTIFICADOR_NO_EXPORTAR", "dominio": "motor"}])
        r = e.exportar_escena(self.raiz)
        self.assertEqual([c["id"] for c in r["capas"]], ["cerebro", "lesion", "fmri_0"])
        self.assertEqual(r["capas"][2]["umbral"], 3.35)
        self.assertTrue(r["capas"][1]["simulada"])
        self.assertFalse(r["capas"][1]["borrador"])
        self.assertNotIn("IDENTIFICADOR_NO_EXPORTAR", json.dumps(r))
        self.assertNotIn(str(self.raiz), json.dumps(r))
        self.assertTrue(any("unidad" in aviso for aviso in r["avisos"]))

    def test_rutas_externas_y_symlinks_se_rechazan(self):
        self.guardar("anat.nii.gz", self.t1)
        (self.raiz / "enlace.nii.gz").symlink_to(self.raiz / "anat.nii.gz")
        for ruta in ("../externo.nii.gz", str(self.raiz / "anat.nii.gz"), "enlace.nii.gz"):
            with self.assertRaises(e.CapaNoUtilizable):
                e._ruta(self.raiz, ruta)

    def test_no_finitos_4d_y_unidades_ambiguas(self):
        for i, (datos, unidad) in enumerate(((np.full(self.t1.shape, np.nan, np.float32), "mm"),
                                           (np.zeros((5, 5, 5, 2), np.float32), "mm"),
                                           (self.t1, "unknown"))):
            archivo = self.guardar(f"invalido_{i}.nii.gz", datos, unidad=unidad)
            with self.assertRaises(e.CapaNoUtilizable):
                e._imagen(archivo)

    def test_presupuesto_malla_no_elimina_focos_silenciosamente(self):
        mascara = np.zeros(self.t1.shape, np.float32); mascara[4:8, 4:8, 4:8] = 1
        with patch.object(e, "MAX_CARAS_CAPA", 2):
            with self.assertRaises(e.CapaNoUtilizable) as error:
                e._isosuperficie(mascara, .5, self.afin)
        self.assertEqual(error.exception.codigo, "tamano")

    def test_fibras_muestreadas_sin_deformar_y_deterministas(self):
        fibras = []
        for i in range(300):
            p = np.stack((np.linspace(8, 22, 12), np.full(12, 10 + i / 100), np.linspace(9, 20, 12)), axis=1)
            fibras.append(nib.affines.apply_affine(self.afin, p).astype(np.float32))
        archivo = self.raiz / "CST_izq.tck"
        nib.streamlines.save(nib.streamlines.Tractogram(fibras, affine_to_rasmm=np.eye(4)), archivo)
        ref = nib.Nifti1Image(self.t1, self.afin)
        a, n = e._tracto(archivo, ref, "CST_izq", "Corticoespinal izquierdo", 125_000)
        b, _ = e._tracto(archivo, ref, "CST_izq", "Corticoespinal izquierdo", 125_000)
        self.assertEqual(a, b)
        self.assertEqual(a["fibras_mostradas"], 250)
        self.assertEqual(a["fibras_originales"], 300)
        longitudes = np.frombuffer(base64.b64decode(a["longitudes"]), dtype="<u4")
        puntos = np.frombuffer(base64.b64decode(a["vertices"]), dtype="<f4").reshape(-1, 3)
        self.assertEqual(longitudes.sum(), n)
        originales = {f.tobytes() for f in fibras}
        for f in np.split(puntos, np.cumsum(longitudes)[:-1]):
            self.assertIn(f.tobytes(), originales)
        c, n = e._tracto(archivo, ref, "CST_izq", "Haz", 100)
        self.assertLessEqual(n, 100)
        self.assertTrue(np.all(np.frombuffer(base64.b64decode(c["longitudes"]), dtype="<u4") == 12))

    def test_fibras_fuera_del_t1_se_rechazan(self):
        archivo = self.raiz / "haz.tck"
        nib.streamlines.save(nib.streamlines.Tractogram([np.array([[0, 0, 0], [1000, 1000, 1000]], np.float32)], affine_to_rasmm=np.eye(4)), archivo)
        with self.assertRaises(e.CapaNoUtilizable):
            e._tracto(archivo, nib.Nifti1Image(self.t1, self.afin), "haz", "Haz", 100)

    def test_previa_solo_anatomia_lesion_y_parcelas_completas(self):
        self.guardar("brain.nii.gz", self.t1)
        lesion = np.zeros(self.t1.shape, np.uint8); lesion[10:13, 10:13, 10:13] = 1
        self.guardar("lesion/lesion.nii.gz", lesion, unidad="unknown")
        atlas = np.zeros(self.t1.shape, np.uint8)
        atlas[6:16, 6:16, 6:16] = 5
        atlas[18:28, 6:16, 6:16] = 105
        self.guardar("atlas_t1.nii.gz", atlas)
        r = e.exportar_escena(self.raiz, "previa")
        self.assertEqual([c["tipo"] for c in r["capas"]], ["cerebro", "lesion", "parcela"])
        self.assertIn("hereda los milímetros del T1", r["capas"][1]["fuente"])
        parcela = r["capas"][2]
        self.assertEqual(parcela["codigo"], 5)
        self.assertEqual(parcela["lado"], "izq")
        self.assertEqual(parcela["voxeles_solapamiento"], 27)
        self.assertAlmostEqual(parcela["solapamiento_ml"], 27 * 1.5 ** 3 / 1000)
        v, _ = self.decodificar(parcela)
        nativos = nib.affines.apply_affine(np.linalg.inv(self.afin), v)
        self.assertTrue(np.allclose(nativos.min(axis=0), 5.5))
        self.assertTrue(np.allclose(nativos.max(axis=0), 15.5))

    def test_lesion_sin_unidad_no_hereda_si_afin_difiere(self):
        self.guardar("brain.nii.gz", self.t1)
        lesion = np.zeros(self.t1.shape, np.uint8); lesion[10:13, 10:13, 10:13] = 1
        afin = self.afin.copy(); afin[0, 3] += 2
        self.guardar("lesion/lesion.nii.gz", lesion, afin, unidad="unknown")
        r = e.exportar_escena(self.raiz, "previa")
        self.assertEqual([c["tipo"] for c in r["capas"]], ["cerebro"])
        self.assertTrue(any("afín no coincide" in aviso for aviso in r["avisos"]))

    def test_cli_json_unico_sin_stderr(self):
        self.guardar("brain.nii.gz", self.t1)
        lesion = np.zeros(self.t1.shape, np.uint8); lesion[10:13, 10:13, 10:13] = 1
        self.guardar("lesion/lesion.nii.gz", lesion)
        p = subprocess.run([sys.executable, "-B", e.__file__, "--previa", str(self.raiz)], capture_output=True, text=True, check=True)
        r = json.loads(p.stdout)
        self.assertEqual(len(r["capas"]), 2)
        self.assertEqual(p.stderr, "")

    @unittest.skipUnless(os.environ.get("ELOCUENTE_PRUEBA_ESCENA_DEMO") == "1", "Demo público optativo")
    def test_demo_publico_real(self):
        datos = Path(__file__).resolve().parents[1] / "demo/reporte/datos"
        r = e.exportar_escena(datos)
        self.assertEqual(len(r["capas"]), 9)
        cerebro = r["capas"][0]
        self.assertGreaterEqual(cerebro["numero_triangulos"], 65_000)
        self.assertLessEqual(cerebro["numero_triangulos"], 105_000)
        self.assertEqual(sum(c["tipo"] == "fmri" for c in r["capas"]), 4)
        self.assertEqual(sum(c["tipo"] == "tracto" for c in r["capas"]), 4)
        self.assertLessEqual(sum(c["numero_vertices"] for c in r["capas"] if c["tipo"] == "tracto"), 125_000)
        for capa in r["capas"]:
            if "caras" in capa:
                self.decodificar(capa)
        self.assertNotIn(str(datos), json.dumps(r))


if __name__ == "__main__":
    unittest.main()
