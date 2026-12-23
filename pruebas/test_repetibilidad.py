#!/usr/bin/env python3
"""Repetibilidad entre sesiones con respuesta conocida: la plantilla MNI hace de voluntario, la segunda sesión está girada
y la activación de la mano, corrida 4 mm. Necesita FSL."""
import json, sys, tempfile, unittest
from importlib.util import find_spec
from pathlib import Path

import nibabel as nib
import numpy as np
from scipy.ndimage import map_coordinates

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validacion"))
import repetibilidad as R

STD = Path(R.FSL) / "data/standard"
MANO, PIE = np.array([-38.0, -24, 58]), np.array([-6.0, -34, 66])


def giro(grados, mover):
    a, b, c = np.deg2rad(grados)
    X = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    Y = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    Z = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    M = np.eye(4); M[:3, :3] = Z @ Y @ X; M[:3, 3] = mover
    return M


@unittest.skipUnless((STD / "MNI152_T1_2mm_brain.nii.gz").is_file() and find_spec("matplotlib"), "sin FSL o sin matplotlib")
class TestRepetibilidad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); d = cls.d = Path(cls.tmp.name)
        cls.M = giro((6, -4, 8), (5, -7, 9))                 # x_A = M · x_B
        cls.A = cls.caso(d / "sub-01_ses-test", np.eye(4), MANO); cls.B = cls.caso(d / "sub-01_ses-retest", np.linalg.inv(cls.M), MANO + [0, 4, 0])
        cls.sale = d / "comparacion/sub-01"; cls.r = R.comparar(str(cls.A), str(cls.B), str(cls.sale))
        cls.f = {x["tarea"]: x["vias"]["AFNI"] for x in cls.r["entre_sesiones"]}

    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    @staticmethod
    def caso(d, T, mano):
        """T lleva el mundo de la plantilla al de esta sesión. B además guarda los ejes en otro orden, como un T1 sagital."""
        t1 = cer = nib.load(STD / "MNI152_T1_2mm_brain.nii.gz")  # sin cráneo, como lo entrega la suite
        aff = t1.affine if np.allclose(T, np.eye(4)) else np.array([[0, 0, 2, -90], [2, 0, 0, -126], [0, 2, 0, -72], [0, 0, 0, 1.0]])
        forma = t1.shape if aff is t1.affine else (109, 91, 91)
        x = nib.affines.apply_affine(np.linalg.inv(T) @ aff, np.indices(forma).reshape(3, -1).T)
        toma = lambda i: map_coordinates(np.asanyarray(i.dataobj).astype(np.float32), nib.affines.apply_affine(np.linalg.inv(i.affine), x).T, order=1).reshape(forma)
        for s in ("mapas", "lateralidad", "reporte/datos"): (d / s).mkdir(parents=True)
        nib.save(nib.Nifti1Image(toma(t1), aff), d / "anat.nii.gz"); dentro = toma(cer) > 0
        mancha = lambda c, t: t * np.exp(-((x - c) ** 2).sum(1) / (2 * 7.0 ** 2)).reshape(forma)
        ruido = np.random.default_rng(int(abs(T[0, 3]) * 10)).normal(0, .05, forma)
        for lab, t in (("c01_mano", mancha(mano, 12)), ("c01_pie", mancha(PIE, 9))):
            nib.save(nib.Nifti1Image(np.where(dentro, t + ruido, 0).astype(np.float32), aff), d / f"mapas/t_{lab}_par.nii.gz")
        cero = nib.Nifti1Image(np.zeros((91, 109, 91, 3), np.float32), t1.affine)
        cero.header.set_intent(2006); nib.save(cero, d / "lateralidad/mni2t1_warp.nii.gz")
        m = lambda n, lab: {"nombre": n, "lab": lab, "serie": "Motor", "dominio": "motor", "fuente": "tarea", "umbral": 3.3}
        (d / "reporte/datos/resumen.json").write_text(json.dumps({"mapas": [m("Mano", "c01_mano"), m("Pies", "c01_pie")], "qc": [{"serie": "Motor", "mov": "0.05 mm", "tsnr": 200, "censura": 0}],
            "lateralidad": {"rois": {"frontal": {"li_bootstrap": .5 if T[0, 3] else .62}}}}))
        (d / "caso.json").write_text(json.dumps({"corridas": [{"nombre": "Motor", "paradigma": "motor"}]}))
        return d

    def test_registro_recupera_el_giro(self):
        self.assertLess(self.r["registro"]["error_max_mm"], 1.0)
        S = lambda f: str(self.sale / f)
        H, _ = R.alinear(None, None, S)          # ya está hecho: sólo lee las matrices
        x = np.array([[0, 0, 0], [60, 0, 20], [-60, 0, 20], [0, 60, 20], [0, -90, 20], [0, 0, 75]], float)
        self.assertLess(np.linalg.norm(nib.affines.apply_affine(H @ H, x) - nib.affines.apply_affine(self.M, x), axis=1).max(), 1.0)

    def test_encuentra_los_4_mm_de_la_mano_y_nada_en_el_pie(self):
        self.assertAlmostEqual(self.f["Mano"]["region"]["centro_mm"], 4, delta=1.0); self.assertAlmostEqual(self.f["Mano"]["region"]["pico_mm"], 4, delta=2.0)
        self.assertLess(self.f["Pies"]["region"]["centro_mm"], 1.0); self.assertLessEqual(self.f["Pies"]["region"]["pico_mm"], 2.0)
        self.assertEqual(self.f["Mano"]["region"]["hemisferio"], "izquierdo")

    def test_dice(self):
        for k in ("dice", "dice_region", "dice_region_mismo_tamano"):
            self.assertGreater(self.f["Pies"][k], .93); self.assertLess(self.f["Mano"][k], self.f["Pies"][k])
        a = np.zeros((9, 9, 9), bool); a[2:5] = True; b = np.roll(a, 1, 0)
        self.assertAlmostEqual(R.dice(a, b), 2 / 3, places=2); self.assertIsNone(R.dice(a & False, a & False))

    def test_region_por_el_nombre_del_contraste(self):
        r = lambda nombre, corrida, dom="motor": R.regiones_de({"nombre": nombre, "clave": (R.sin_acentos(corrida), ""), "dominio": dom})[0][1]
        corrida = "Motor · mano, pie y labios en una corrida"
        self.assertEqual([r(n, corrida) for n in ("Mano", "Pies", "Labios")], [[7, 17], [7, 17, 26], [7, 17, 42]])
        self.assertEqual(r("Movimiento", "cl_motor_pie"), [7, 17, 26]); self.assertEqual(r("Palabras", "cl_leng_palabras", "lenguaje"), [5, 6])

    def test_mismo_caso_no_se_compara_consigo(self):
        self.assertEqual(R.comparar(str(self.A), str(self.A), str(self.d / "mismo"), figura=False)["entre_sesiones"], [])

    def test_resumen_de_varias_personas(self):
        otra = json.loads(json.dumps(self.r)); otra["sesiones"] = ["sub-02_ses-test", "sub-02_ses-retest"]; otra["lateralidad"] = {"frontal": [.2, -.1, .3]}
        x = R.resumir([self.r, otra]); f = x["lateralidad"]["frontal"]
        self.assertEqual((x["personas"], f["n"], f["mismo_lado"]), (2, 2, 1)); self.assertAlmostEqual(f["diferencia_mediana"], .21)
        self.assertEqual(x["tareas"]["Mano"]["AFNI"]["dice_region"]["n"], 2); self.assertNotIn("FSL", x["tareas"]["Mano"])

    def test_mosaico_en_convencion_radiologica(self):
        import repetibilidad_grupo as G
        t1, a, b = G.corte(str(self.d), "sub-01", "Mano")     # mano en el hemisferio izquierdo: a la derecha de la imagen
        medio = np.nonzero(t1 > 0)[1].mean()
        self.assertGreater(np.nonzero(a)[1].mean(), medio + 8); self.assertGreater(np.nonzero(b)[1].mean(), medio + 8)
        self.assertGreater(np.nonzero(b)[0].mean(), np.nonzero(a)[0].mean())   # la segunda, 4 mm más adelante: más arriba

    def test_pagina(self):
        h = (self.sale / "index.html").read_text(); self.assertTrue((self.sale / "cortes.png").stat().st_size > 20000)
        self.assertIn("No es un diagnóstico", h); self.assertIn("+0.62", h); self.assertNotIn("None", h); self.assertNotIn("nan", h.lower().replace("finan", ""))


if __name__ == "__main__":
    unittest.main()
