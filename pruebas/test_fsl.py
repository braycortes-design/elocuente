"""Segunda vía con FSL y recorte único del cerebro. Datos sintéticos; las partes que piden FSL se omiten si no está."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import nibabel as nib
import numpy as np

from pipeline import p9_fsl, suite


FEAT_MODEL = shutil.which("feat_model", path=p9_fsl.ENV["PATH"])
SLICETIMER = shutil.which("slicetimer", path=p9_fsl.ENV["PATH"])


class Carpeta(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)

    def nii(self, nombre, datos, afin=np.eye(4), tr=None):
        im = nib.Nifti1Image(datos, afin)
        if tr:
            im.header.set_zooms((1, 1, 1, tr))
        im.header.set_xyzt_units("mm", "sec")
        nib.save(im, self.d / nombre)
        return str(self.d / nombre)


class RecorteUnico(Carpeta):
    """El anat de afni_proc ya viene sin cráneo: ni FAST ni el registro deben volver a recortarlo."""

    def setUp(self):
        super().setUp()
        self.ordenes = []
        self.anat = self.nii("anat.nii.gz", np.ones((6, 6, 6), np.float32))
        for objeto, valor in (("CACHE", str(self.d / "cache")), ("correr", lambda c, *a, **k: self.ordenes.append(str(c)))):
            p = patch.object(suite, objeto, valor); p.start(); self.addCleanup(p.stop)

    def test_fast_recibe_el_anat_intacto(self):
        CA = suite.carpeta_anat(self.anat)
        suite.segmentar(self.anat, CA, "log")
        self.assertNotRegex(" ".join(self.ordenes), r"\bbet\b")
        np.testing.assert_array_equal(nib.load(f"{CA}/t1_brain.nii.gz").get_fdata(), nib.load(self.anat).get_fdata())

    def test_registro_usa_el_anat_intacto(self):
        suite.registro_mni(self.anat, suite.carpeta_anat(self.anat), "log")
        self.assertNotRegex(" ".join(self.ordenes), r"\bbet\b")
        self.assertIn(f"flirt -in '{self.anat}'", " ".join(self.ordenes))

    def test_no_reutiliza_mascaras_del_metodo_anterior(self):
        vieja = os.path.join(suite.CACHE, "anat", suite.huella_volumen(self.anat))
        os.makedirs(vieja)
        Path(vieja, "parenquima.nii.gz").write_text("con doble recorte")
        CA = suite.carpeta_anat(self.anat)
        self.assertNotEqual(CA, vieja)
        self.assertFalse(os.path.exists(os.path.join(CA, "parenquima.nii.gz")))


class Diseno(Carpeta):
    def corrida(self, **kw):
        tr, n = 2.0, 60
        bold = self.nii("bold.nii.gz", np.ones((4, 4, 5, n), np.float32), tr=tr)
        ev = self.d / "events.tsv"
        ev.write_text("onset\tduration\ttrial_type\n" + "".join(
            f"{o}\t10\t{t}\n" for o, t in ((10, "tarea"), (30, "control_a"), (50, "tarea"), (70, "control_a"), (90, "tarea"))))
        cen = np.ones(n - 2); cen[[5, 20]] = 0
        np.savetxt(self.d / "censura.1D", cen, fmt="%d")
        conds = [dict(tipo="tarea", lab="tarea"), dict(tipo="control_a", lab="control_a")]
        return {"serie": "x", "bold": bold, "events": str(ev), "tr": tr, "tiempos": None, "blur": 4, "ndelete": 2,
                "censura": str(self.d / "censura.1D"), "condiciones": conds, "cache": str(self.d),
                "mapas": [{"lab": "tarea", "pesos": {"tarea": 1.0, "control_a": -1.0}}], **kw}

    def modelo(self, c):
        ruta = p9_fsl.escribir_fsf(c, str(self.d), str(self.d / "t1_brain"), 60)
        r = subprocess.run([FEAT_MODEL, ruta[:-4], str(self.d / "confusores.txt")], env=p9_fsl.ENV, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        leer = lambda e: np.array([[float(x) for x in l.split()] for l in Path(ruta[:-4] + e).read_text().splitlines()  # noqa: E731
                                   if l.strip() and l[0] != "/"])
        return leer(".mat"), leer(".con")

    @unittest.skipUnless(FEAT_MODEL, "sin FSL")
    def test_feat_acepta_el_diseno_y_el_contraste(self):
        for tiempos, columnas in ((None, 4), ([0, .4, .8, 1.2, 1.6], 2)):
            X, C = self.modelo(self.corrida(tiempos=tiempos))
            self.assertEqual(X.shape, (58, columnas + 2))          # condiciones (y derivadas) más dos volúmenes censurados
            esperado = [1, 0, -1, 0] if tiempos is None else [1, -1]
            np.testing.assert_allclose(C[0], esperado + [0, 0], atol=1e-6)
            self.assertEqual([int(np.argmax(np.abs(X[:, k]))) for k in (-2, -1)], [5, 20])

    @unittest.skipUnless(FEAT_MODEL, "sin FSL")
    def test_el_cero_se_mueve_con_los_volumenes_quitados(self):
        X, _ = self.modelo(self.corrida(tiempos=[0] * 5))
        x = X[:, 0] - X[:3, 0].mean()
        # Primer bloque a los 10 s de la serie completa: 6 s tras quitar dos volúmenes. La respuesta sube después.
        self.assertGreater(int(np.argmax(x > 0.3 * x.max())), 3)
        self.assertLess(int(np.argmax(x > 0.3 * x.max())), 8)

    def test_censura_de_otra_longitud_se_rechaza(self):
        with self.assertRaisesRegex(ValueError, "volúmenes"):
            p9_fsl.confusores(str(self.d / "censura.1D") if self.corrida() else None, None, 2, 40)

    def test_sin_censura_ni_fisiologia_no_hay_confusores(self):
        np.savetxt(self.d / "c.1D", np.ones(20), fmt="%d")
        self.assertIsNone(p9_fsl.confusores(str(self.d / "c.1D"), None, 0, 20))

    @unittest.skipUnless(SLICETIMER, "sin FSL")
    def test_signo_del_tiempo_de_corte(self):
        """Una señal muestreada con retraso distinto en cada corte debe quedar alineada, y no con el doble de retraso."""
        tr, n, f = 3.0, 120, 1 / 30
        t = np.array([0, 1.5, .3, 1.8, .6, 2.1, .9, 2.4, 1.2, 2.7])
        v = np.arange(n) * tr
        d = np.stack([np.broadcast_to(1000 + 50 * np.sin(2 * np.pi * f * (v + x)), (4, 4, n)) for x in t], 2).astype(np.float32)
        self.nii("s.nii.gz", d, tr=tr)
        np.savetxt(self.d / "c.txt", p9_fsl.tiempos_fsl(t, tr), fmt="%.6f")
        subprocess.run(["slicetimer", "-i", "s", "-o", "o", f"--tcustom={self.d}/c.txt", "-r", str(tr)], cwd=self.d,
                       env=p9_fsl.ENV, check=True)
        o = nib.load(self.d / "o.nii.gz").get_fdata()[2, 2][:, 10:-10]
        fase = np.angle(((o - o.mean(1, keepdims=True)) * np.exp(-2j * np.pi * f * v[10:-10])).sum(1)) / (2 * np.pi * f)
        self.assertLess(np.ptp(fase), 0.05)


class Entrada(Carpeta):
    """Lo que suite.py le manda a FEAT, sin correr nada."""

    def preparar(self, **kw):
        A = self.d / "glm" / "afni"; A.mkdir(parents=True)
        (A.parent / "resumen.json").write_text(json.dumps({"volumenes_quitados_inicio": 2}))
        (A / "censor_x_combined_2.1D").write_text("1\n")
        (A / "final_epi_vr_base_min_outlier+orig.HEAD").write_text("")
        bold = self.nii("bold.nii.gz", np.ones((3, 3, 4, 30), np.float32), tr=2.0)
        ev = self.d / "ev.tsv"; ev.write_text("onset\tduration\ttrial_type\n10\t10\ttarea\n")
        c = {"nombre": "Serie", "bold_nii": bold, "events_nii": str(ev), "protocolo": {"volumenes": 30},
             "meta": {"RepetitionTime": 2.0, "SliceTiming": [0, .5, 1, 1.5], "SliceEncodingDirection": "k-"}, **kw}
        mp = {"lab": "c01_tarea", "nombre": "Tarea", "pesos": {"tarea": 1.0}, "par": "p", "umbral": 3.4, "gl": 20, "dominio": "motor",
              "corrida": 1, "stats": str(A / "stats.nii.gz")}
        reposo = {"corrida": 1, "fuente": "reposo", "lab": "r"}
        caso = self.d / "caso"; caso.mkdir()

        def falso(cmd, *a, **k):
            (caso / "segunda_via" / "segunda_via.json").write_text('{"corridas": [], "mapas": {}, "omitidas": []}')
        with patch.object(suite, "correr", falso), patch.object(suite, "CACHE", str(self.d / "cache")):
            r = suite.segunda_via(str(caso), {"corridas": [c]}, [mp, reposo], self.nii("anat.nii.gz", np.ones((3, 3, 3), np.float32)),
                                  "par", "CA", None, 4, None, "log")
        e = caso / "segunda_via" / "entrada.json"
        return r, json.loads(e.read_text()) if e.exists() else None

    def test_mismos_cortes_que_afni_y_sin_reposo(self):
        _, e = self.preparar()
        self.assertEqual(e["corridas"][0]["tiempos"], [1.5, 1, .5, 0])
        self.assertEqual(e["corridas"][0]["ndelete"], 2)
        self.assertEqual([m["lab"] for m in e["corridas"][0]["mapas"]], ["c01_tarea"])

    def test_fase_invertida_se_omite_y_se_dice(self):
        r, e = self.preparar(blip_inverso="x.nii.gz")
        self.assertIsNone(e)
        self.assertIn("distorsión", r["omitidas"][0]["motivo"])


class Acuerdo(unittest.TestCase):
    def setUp(self):
        self.t = np.full((40, 40, 40), .5, np.float32); self.z = self.t.copy()
        self.t[5:12, 5:12, 5:12] = 6; self.z[7:14, 5:12, 5:12] = 6          # se tocan
        self.z[30:36, 30:36, 30:36] = 5                                     # sólo FSL, aparte
        self.dist = np.abs(np.arange(40) - 25)[:, None, None] * np.ones((40, 40, 40))

    def comparar(self, **kw):
        return p9_fsl.comparar(self.t, self.z, 3.4, 90, np.eye(4), (1, 1, 1), **kw)

    def test_conserva_lo_que_ve_un_solo_programa(self):
        a, r = self.comparar(dist=self.dist)
        self.assertEqual([int((a == k).sum()) for k in (1, 2, 3)], [2 * 49, 2 * 49 + 216, 5 * 49])
        self.assertEqual(len(r["aislados_fsl"]), 1)
        self.assertEqual(r["aislados_fsl"][0]["lesion_mm"], 5.0)
        self.assertEqual(r["aislados_afni"], [])
        self.assertAlmostEqual(r["lesion"]["solo_fsl_ml"], 0.22)
        self.assertEqual((r["lesion"]["afni_mm"], r["lesion"]["fsl_mm"]), (14.0, 5.0))

    def test_mapas_vacios(self):
        self.t[:] = self.z[:] = .5
        a, r = self.comparar(dist=self.dist)
        self.assertFalse(a.any())
        self.assertIsNone(r["dice"])
        self.assertIsNone(r["lesion"]["fsl_mm"])
        json.dumps(r, allow_nan=False)

    def test_lateralidad_discordante_se_dice(self):
        rois = np.zeros((40, 40, 40), int)
        rois[4:14, 4:14, 4:14] = 1; rois[28:38, 28:38, 28:38] = 2
        self.z[5:14, 5:12, 5:12] = .5
        _, r = self.comparar(rois=rois)
        self.assertEqual((r["li"]["afni"]["lado"], r["li"]["fsl"]["lado"]), ("izquierdo", "derecho"))
        self.assertFalse(r["li"]["coinciden"])


class Notas(Acuerdo):
    def test_avisa_si_fsl_queda_mas_cerca_de_la_lesion(self):
        _, r = self.comparar(dist=self.dist)
        n = p9_fsl.notas(r, lambda ijk: "Giro de prueba")
        t = " ".join(x["texto"] for x in n)
        self.assertIn("FSL marca activación a 5 mm de la lesión; AFNI, a 14 mm", t)
        self.assertIn("Sólo FSL: 0.22 mL en Giro de prueba, a 5 mm de la lesión", t)
        self.assertEqual(len([x for x in n if "mm" in x]), 1)

    def test_texto_no_presenta_el_acuerdo_como_prueba(self):
        _, r = self.comparar(dist=self.dist)
        sv = {"mapas": {"a": {"nombre": "Verbos", "comparable": True, "notas": p9_fsl.notas(r), **r}, "b": {"nombre": "Otro", "comparable": False}}}
        t = p9_fsl.texto(sv)
        self.assertIn("El mapa oficial es el de AFNI", t)
        self.assertIn("no demuestra función", t)
        self.assertNotIn("Otro", t)
        self.assertEqual(p9_fsl.texto({"mapas": {}}), "")


if __name__ == "__main__":
    unittest.main()
