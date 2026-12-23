"""El filtro del cerebelo en p3_tractos.py, con fibras inventadas. El efecto en un cerebro real se mide aparte."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
import p3_tractos as p


class Cerebelo(unittest.TestCase):
    def setUp(self):
        self.r = np.zeros((40, 40, 40), bool)
        self.r[20:, :, :10] = True   # «cerebelo»: abajo y a un lado

    def mide(self, puntos_vox, zoom=2.0):
        v = np.asarray(puntos_vox, float)
        return p.recorrido_mm(v * zoom, v, self.r)

    def test_la_que_baja_derecho_no_entra(self):
        self.assertEqual(self.mide([(10, 20, z) for z in range(35, 2, -1)]), 0.0)

    def test_la_que_da_vuelta_entra_de_lleno(self):
        baja = [(10, 20, z) for z in range(35, 5, -1)]
        self.assertGreater(self.mide(baja + [(x, 20, 5) for x in range(11, 36)]), p.CEREBELO_MM)

    def test_rozar_el_borde_se_tolera(self):
        baja = [(19, 20, z) for z in range(35, 2, -1)]
        baja[27] = (20, 20, 8)
        x = self.mide(baja)
        self.assertGreater(x, 0); self.assertLess(x, p.CEREBELO_MM)

    def test_se_mide_en_milimetros_y_no_en_puntos(self):
        gruesa = [(x, 20, 5) for x in range(22, 32)]
        fina = [(x, 20, 5) for x in np.arange(22, 31.01, .25)]
        self.assertAlmostEqual(self.mide(gruesa), 18.0); self.assertAlmostEqual(self.mide(fina), 18.0)
        self.assertAlmostEqual(self.mide(gruesa, 1.0), 9.0)

    def test_fibra_de_un_punto(self):
        self.assertEqual(self.mide([(25, 20, 5)]), 0.0)


if __name__ == "__main__":
    unittest.main()
