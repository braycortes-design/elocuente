#!/usr/bin/env python3
"""Cada movimiento contra los otros: la fórmula sola y, si están los datos públicos, contra el contraste que calculó AFNI."""
import glob, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import entre_movimientos as M
import suite

AFNI = Path(os.environ.get("DS114_AFNI", os.path.expanduser("~/proyectos/fmri_tareas/resultados")))


class TestFormula(unittest.TestCase):
    def setUp(self):
        n = 60; t = np.arange(n); g = np.random.default_rng(1)
        self.X = np.stack([np.ones(n), (t // 10 % 3 == 0).astype(float), (t // 10 % 3 == 1).astype(float)], 1); self.g, self.n = g, n
        self.C = np.array([[0, 1, 0], [0, 1, -1.0]])
        self.tau = np.abs(t[:, None] - t[None])

    def test_sin_correlacion_es_la_t_de_siempre(self):
        F = M.factores(0.0, 0.0, 0.0, self.X, self.tau, self.C)
        np.testing.assert_allclose(F, np.sqrt(np.einsum("ki,ij,kj->k", self.C, np.linalg.inv(self.X.T @ self.X), self.C)), rtol=1e-10)

    def test_con_correlacion_y_volumenes_censurados(self):
        a, lam = .6, .4; quedan = np.r_[0:20, 23:60]; tau = np.abs(quedan[:, None] - quedan[None]); X = self.X[quedan]
        V = np.where(tau == 0, 1.0, lam * a ** np.maximum(tau - 1, 0)); V[np.abs(V) < 1e-4] = 0
        F = M.factores(a, 0.0, lam, X, tau, self.C)
        np.testing.assert_allclose(F ** 2, np.einsum("ki,ij,kj->k", self.C, np.linalg.inv(X.T @ np.linalg.inv(V) @ X), self.C), rtol=1e-8)

    def test_matriz_con_lista_de_volumenes(self):
        with tempfile.TemporaryDirectory() as d:
            cab = '# <matrix\n#  ColumnLabels = "Run#1Pol#0 ; mano#0 ; pie#0"\n#  GoodList = "0..3,6..9"\n# >\n'
            (Path(d) / "X.xmat.1D").write_text(cab + "\n".join(f" 1 {i % 2} {i % 3}" for i in range(8)) + "\n# </matrix>\n")
            X, buenos, col = M.matriz(d)
        self.assertEqual((X.shape, list(buenos), col), ((8, 3), [0, 1, 2, 3, 6, 7, 8, 9], ["Run#1Pol#0", "mano#0", "pie#0"]))

    def test_cuando_aplica(self):
        c = lambda *n: [{"tipo": x} for x in n]
        self.assertTrue(M.aplica(c("mano", "pies", "labios"), "motor")); self.assertFalse(M.aplica(c("mano"), "motor"))
        self.assertFalse(M.aplica(c("palabras", "rimas"), "lenguaje")); self.assertFalse(M.aplica(c("mano", "pies", "control_quieto"), "motor"))


class TestSuite(unittest.TestCase):
    """Cuándo pide la suite esta capa y con qué, sin correr nada."""

    def pedir(self, tipos, dominio="motor"):
        with tempfile.TemporaryDirectory() as d:
            ev = Path(d) / "ev.tsv"; ev.write_text("onset\tduration\ttrial_type\n" + "".join(f"{10 * k}\t10\t{x}\n" for k, x in enumerate(tipos)))
            c = {"nombre": "Serie", "dominio": dominio, "events_nii": str(ev), "protocolo": {"volumenes": 60}, "meta": {"RepetitionTime": 2.0}, "nombres": {"Finger": "Dedos"}}
            mapas = suite.mapas_de(c, 0)
            for mp in mapas:
                mp.update(stats="/glm/afni/stats.nii.gz", umbral=3.4)
            antes = json.dumps(mapas); ordenes = []

            def falso(cmd, *a, **k):
                ordenes.append([str(x) for x in cmd])
                if cmd[1].endswith("entre_movimientos.py"):
                    (Path(cmd[3]) / "entre_movimientos.json").write_text(json.dumps({"mapas": {mp["lab"]: {"archivo": f"t_{mp['lab']}.nii.gz", "contra": []} for mp in mapas}, "omitidas": []}))
            with patch.object(suite, "correr", falso):
                r = suite.capa_movimientos(d, {"corridas": [c]}, mapas, "par", "cerebro", None, "log")
            self.assertEqual(json.dumps(mapas), antes)   # el mapa oficial no se toca
            return r and json.loads((Path(d) / "entre_movimientos/entrada.json").read_text()), ordenes, r and json.loads(antes)

    def test_varios_movimientos(self):
        e, ordenes, _ = self.pedir(["Finger", "Foot", "Lips"])
        self.assertEqual([m["condicion"] for m in e["corridas"][0]["mapas"]], ["dedos", "foot", "lips"])
        self.assertEqual(e["corridas"][0]["afni"], "/glm/afni")
        self.assertEqual(len([o for o in ordenes if o[1].endswith("enmascarar.py")]), 3)   # el mismo recorte que el mapa oficial

    def test_no_se_pide_si_no_hay_contra_que_comparar(self):
        for tipos, dominio in ((["Finger"], "motor"), (["Finger", "Foot", "control_quieto"], "motor"), (["a", "b"], "lenguaje")):
            self.assertEqual(self.pedir(tipos, dominio)[:2], (None, []))


@unittest.skipUnless(glob.glob(str(AFNI / "sub-01_ses-test/afni/stats.*_REML+orig.HEAD")), "sin los resultados de ds000114")
class TestContraAFNI(unittest.TestCase):
    def test_igual_que_3dREMLfit(self):
        import nibabel as nib
        d = AFNI / "sub-01_ses-test/afni"; conds = ["dedos", "pie", "labios"]
        T, afin, dif = M.contrastar(str(d), conds); self.assertLess(dif["max"], .01)
        e = nib.load(glob.glob(str(d / "stats.*_REML+orig.HEAD"))[0]); l = e.header.get_volume_labels(); D = np.asanyarray(e.dataobj).squeeze()
        np.testing.assert_allclose(afin, e.affine)
        for c in conds:
            suya = D[..., l.index(f"{c}_vs_resto#0_Tstat")]; w = suya != 0
            self.assertLess(float(np.abs(T[c][0][w] - suya[w]).max()), .01, c)


if __name__ == "__main__":
    unittest.main()
