"""Segunda opinión de los tractos con DSI Studio (p10_dsi.py). Todo con datos inventados: no hace falta tener el programa."""
import gzip
import os
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import nibabel as nib
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import p10_dsi as p  # noqa: E402
from pipeline import suite  # noqa: E402

FORMA, Z = (40, 40, 40), (1.0, 1.0, 1.0)


def tubo(eje=2, x=20, y=20, a=5, b=35, n=20, ancho=1.5):
    """Densidad de un haz recto de n fibras."""
    rng, f = np.random.default_rng(1), []
    for _ in range(n):
        q = np.zeros((16, 3)); otros = [k for k in range(3) if k != eje]
        q[:, eje] = np.linspace(a, b, 16); q[:, otros] = np.array([x, y]) + rng.uniform(-ancho, ancho, 2)
        f.append(q)
    return p.contar(f, np.eye(4), FORMA)


def dicho(m):
    c = np.argwhere(m).mean(0)
    return {"mm": [round(float(v), 1) for v in c], "lugar": "el cerebelo" if c[2] < 10 else None}


class Fibras(unittest.TestCase):
    def test_leer_atlas(self):
        fibras = [np.array([[64, 96, 32], [80, 96, 60], [100, 90, 90]]), np.array([[-32, 0, 320], [0, 10, 300]])]
        pista = b"".join(struct.pack("<I3i", 3 * len(f), *f[0]) + np.diff(f, axis=0).astype(np.int8).tobytes() for f in fibras)
        # El tamaño guardado cuenta 3 por punto; entre una fibra y otra hay 13 bytes más que eso.
        M = np.array([[-1, 0, 0, 78], [0, -1, 0, 76], [0, 0, 1, -50], [0, 0, 0, 1]], np.float32)

        def mat(n, tipo, x):
            x = np.asarray(x); return struct.pack("<5i", tipo, 1, x.size, 0, len(n) + 1) + n.encode() + b"\0" + x.tobytes()
        with tempfile.TemporaryDirectory() as d:
            r = os.path.join(d, "humano")
            with gzip.open(r + ".tt.gz", "wb") as f:
                f.write(mat("trans_to_mni", 10, M.ravel()) + mat("cluster", 40, np.array([1, 0], np.uint16)) + mat("track", 50, np.frombuffer(pista, np.uint8)))
            Path(r + ".txt").write_text("HazA\nHazB\n")
            at = p.leer_atlas(r)
        np.testing.assert_allclose(at["HazB"][0], nib.affines.apply_affine(M, fibras[0] / 32))
        np.testing.assert_allclose(at["HazA"][0], nib.affines.apply_affine(M, fibras[1] / 32))

    def test_contar_no_deja_huecos_con_pasos_de_dos_vóxeles(self):
        v = p.contar([np.array([[5, 5, z] for z in range(2, 31, 2)], float)], np.eye(4), FORMA)
        self.assertTrue((v[5, 5, 2:31] > 0).all())
        self.assertEqual(int((v > 0).sum()), 29)

    def test_contar_no_une_una_fibra_con_la_siguiente(self):
        v = p.contar([np.array([[5, 5, 5], [5, 5, 7]], float), np.array([[30, 30, 30], [30, 30, 32]], float)], np.eye(4), FORMA)
        self.assertEqual(int((v > 0).sum()), 6)

    def test_afin_simple_quita_la_oblicuidad_y_conserva_ejes_y_sentido(self):
        t = np.radians(20)
        A = np.array([[1, 0, 0, 0], [0, np.cos(t), -np.sin(t), 0], [0, np.sin(t), np.cos(t), 0], [0, 0, 0, 1]]) @ np.diag([-2, 2, 3, 1])
        R = p.afin_simple(nib.Nifti1Image(np.zeros((8, 9, 10), np.float32), A))
        np.testing.assert_allclose(R[:3, :3], np.diag([-2, 2, 3]), atol=1e-6)
        sagital = np.array([[0, 0, 3, 0], [-2, 0, 0, 0], [0, 2, 0, 0], [0, 0, 0, 1.0]])
        R = p.afin_simple(nib.Nifti1Image(np.zeros((8, 9, 10), np.float32), sagital))
        np.testing.assert_allclose(R[:3, :3], sagital[:3, :3], atol=1e-6)


class Eleccion(unittest.TestCase):
    def setUp(self):
        self.v = np.zeros(FORMA + (2 * len(p.VIAS),), bool)
        # Cada vía es una columna; la distancia a la lesión (x = 3) crece con su lugar en la lista.
        for k, via in enumerate(p.VIAS):
            self.v[3 + 5 * k, 20, 20, 2 * k] = True
        self.les = np.zeros(FORMA, bool); self.les[3, 20, 20] = True

    def test_sin_lesion(self):
        for les in (None, np.zeros(FORMA, bool)):
            self.assertEqual(tuple(p.elegir(les, self.v, Z)[0]), p.SIN_LESION)

    def test_las_que_pasan_cerca(self):
        e, d = p.elegir(self.les, self.v, Z)
        self.assertEqual(e, {"CST": "siempre", "AF": "siempre", "SLF": "cerca", "FAT": "cerca", "IFOF": "cerca"})   # a 10, 15 y 20 mm
        self.assertEqual(d["atlas_mm"]["UF"], 25.0)

    def test_las_comparadas_van_aunque_queden_lejos(self):
        les = np.zeros(FORMA, bool); les[38, 20, 20] = True
        self.assertEqual(set(p.elegir(les, self.v, Z)[0]), set(p.VIAS) - {"SLF"})


class Comparacion(unittest.TestCase):
    def test_iguales(self):
        r = p.comparar(tubo(), tubo(), Z, dicho)
        self.assertEqual((r["acuerdo"], r["elocuente_pct"], r["dsi_pct"], r["solo_elocuente"], r["solo_dsi"]), ("alto", 100, 100, [], []))

    def test_rama_de_mas(self):
        rama = np.zeros(FORMA, np.float32); rama[2:16, 14:27, 2:9] = tubo().max()
        r = p.comparar(tubo(a=12) + rama, tubo(a=12), Z, dicho)
        self.assertEqual(r["dsi_pct"], 100)
        self.assertLess(r["elocuente_pct"], 100)
        self.assertEqual((len(r["solo_elocuente"]), r["solo_elocuente"][0]["lugar"], r["solo_dsi"]), (1, "el cerebelo", []))

    def test_separados(self):
        self.assertEqual(p.comparar(tubo(x=8), tubo(x=32), Z, dicho)["acuerdo"], "bajo")


class Texto(unittest.TestCase):
    def info(self, **v):
        base = {"via": "CST", "nombre": "Corticoespinal izquierdo", "fibras": 9, "lesion_mm": 0.0, "elocuente_mm": 3.9, "cerca_mm": [1, 2, 3]}
        R = {"vias": [{**base, **v}, {"via": "OR", "nombre": "Radiación óptica derecha", "fibras": 0, "lesion_mm": None, "elocuente_mm": None}],
             "comparacion": [{"id": "CST_izq", "nombre": "Corticoespinal izquierdo", "acuerdo": "parcial", "elocuente_pct": 74, "dsi_pct": 95,
                              "solo_elocuente": [{"ml": 3.3, "mm": [0, 0, 0], "lugar": "el hemisferio cerebeloso izquierdo"}], "solo_dsi": []},
                             {"id": "AF_der", "nombre": "Arqueado derecho", "motivo": "sólo DSI Studio encontró fibras"}]}
        R["notas"] = p.notas(R)
        return R

    def test_la_diferencia_junto_a_la_lesion_va_primero(self):
        R = self.info()
        self.assertEqual(R["notas"][0], {"texto": "Corticoespinal izquierdo y la lesión: en contacto con DSI Studio, a 3.9 mm con Elocuente. Conviene revisar ese borde.",
                                         "mm": [1, 2, 3], "via": "CST"})
        self.assertEqual(R["notas"][2]["via"], "CST")
        self.assertIn("hacia el hemisferio cerebeloso izquierdo", R["notas"][2]["texto"])

    def test_no_avisa_si_la_diferencia_es_chica_o_lejana(self):
        for v in ({"lesion_mm": 3.0}, {"lesion_mm": 40.0, "elocuente_mm": 60.0}, {"lesion_mm": None}):
            self.assertNotIn("y la lesión", self.info(**v)["notas"][0]["texto"])

    def test_borrador_prudente(self):
        t = p.texto(self.info())
        for frase in ("Los tractos oficiales y sus distancias son los de Elocuente", "corticoespinal izquierdo en contacto", "Sin fibras: radiación óptica derecha",
                      "Eso no demuestra que falte el haz", "sin validar", "no demuestra función"):
            self.assertIn(frase, t)
        self.assertEqual(p.texto({"vias": []}), "")

    def test_nombres(self):
        self.assertEqual([p.nombre("OR", "der"), p.nombre("SLF", "izq")], ["Radiación óptica derecha", "Longitudinal superior II y III izquierdo"])


class Programa(unittest.TestCase):
    def test_corre_sin_red_y_no_escribe_en_el_programa(self):
        with patch.object(p.subprocess, "run", return_value=types.SimpleNamespace(stdout="aviso\nDSI Studio (doi:x)\n\x1b[31mlisto\x1b[0m")) as r:
            self.assertEqual(p.dsi("/tmp/x", "--action=rec"), "aviso\nDSI Studio (doi:x)\nlisto")
        orden = r.call_args[0][0]
        self.assertEqual(orden[orden.index("--network") + 1], "none")
        self.assertIn(f"{p.DSI}:{p.DSI}:ro", orden)
        self.assertEqual(sum(x == "-v" for x in orden), 2)

    def test_sin_instalar(self):
        with patch.object(p, "PROGRAMA", "/no/existe"):
            self.assertFalse(p.instalado()[0])

    def test_solo_sigue_lo_que_falta(self):
        with tempfile.TemporaryDirectory() as d:
            pedidos = []

            def dsi(cache, *a):
                ids = next(x for x in a if x.startswith("--track_id=")).split("=")[1].split(","); pedidos.append(ids)
                Path(d, "atk", f"dwi.{ids[0]}.trk.gz").write_bytes(b""); return ""
            with patch.object(p, "dsi", dsi):
                self.assertEqual(p.seguir(d, ["CST"], 2), 2)
                self.assertEqual(p.seguir(d, ["CST", "UF"], 2), 2)
                self.assertEqual(p.seguir(d, ["UF", "CST"], 2), 0)
            self.assertEqual(pedidos[1], ["Association_UncinateFasciculusL", "Association_UncinateFasciculusR"])

    def test_si_no_sale_nada_no_se_guarda_como_hecho(self):
        with tempfile.TemporaryDirectory() as d, patch.object(p, "dsi", lambda *a: "❌no hay memoria\notra"):
            with self.assertRaisesRegex(RuntimeError, "no hay memoria"):
                p.seguir(d, ["CST"], 2)
            self.assertFalse(os.path.exists(os.path.join(d, "hechos.json")))


class Suite(unittest.TestCase):
    def test_etapa_despues_del_bisturi_y_antes_del_dicom(self):
        ids = [e["id"] for e in suite.plan({"corridas": []})]
        self.assertEqual(ids[ids.index("bisturi"):ids.index("dicom") + 1], ["bisturi", "dsi", "dicom"])

    def test_usa_la_difusion_corregida_y_la_lesion(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("eddy.nii.gz", "eddy.eddy_rotated_bvecs", "crudo.nii.gz", "bval", "bvec"):
                Path(d, n).write_text(n)
            f = lambda n: os.path.join(d, n)  # noqa: E731
            ordenes = []
            with patch.object(suite, "correr", lambda c, *a, **k: ordenes.append(c)), patch.object(suite, "CACHE", d):
                suite.segunda_tractos(d, {}, d, (f("crudo.nii.gz"), f("bval"), f("bvec")), "t1", "anat", "les", "log")
                os.remove(f("eddy.nii.gz"))
                suite.segunda_tractos(d, {}, d, (f("crudo.nii.gz"), f("bval"), f("bvec")), "t1", "anat", None, "log")
        a, b = [dict(zip(c[4::2], c[5::2])) for c in ordenes]
        self.assertEqual((a["--dwi"], a["--bvec"], a["--lesion"]), (f("eddy.nii.gz"), f("eddy.eddy_rotated_bvecs"), "les"))
        self.assertEqual((b["--dwi"], b["--bvec"], "--lesion" in b), (f("crudo.nii.gz"), f("bvec"), False))
        self.assertNotEqual(a["--cache"], b["--cache"])


if __name__ == "__main__":
    unittest.main()
