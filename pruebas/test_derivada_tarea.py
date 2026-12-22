"""GLM de tareas con y sin tiempos de corte. Ensayos sintéticos, sin datos clínicos."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import nibabel as nib
import numpy as np

from pipeline import robustez
from tareas import fmri_tareas as glm


AFNI = Path(os.environ.get("SUITE_AFNI", Path.home() / "abin"))
ENV = dict(os.environ, PATH=os.pathsep.join((str(AFNI), str(Path(sys.executable).parent), os.environ["PATH"])),
           AFNI_ENVIRON_WARNINGS="NO", OMP_NUM_THREADS="1")


class Pulsos(unittest.TestCase):
    def test_hora_de_los_pulsos_contra_el_tr_del_nifti(self):
        def estado(paso, origen="lumina_usb", n=80):
            pulsos = [{"t": i * paso, "origen": origen} for i in range(n)]
            return glm.diseno.revisar_pulsos({"triggers": n, "pulsos": pulsos}, 80, 2.5)["estado"]
        self.assertEqual([estado(2.5), estado(2.5, "teclado"), estado(2.51), estado(3), estado(2.5, "otro")],
                         ["cumple", "cumple", "no cumple", "no cumple", "sin dato"])


class Derivada(unittest.TestCase):
    def test_alternativa_quita_solo_la_derivada_de_tarea(self):
        base = ("3dDeconvolve -ortvec stimuli/retroicor.1D retroicor "
                "-ortvec mot_deriv.1D mot_deriv -gltsym 'SYM: +tarea -control'")
        d = " -ortvec stimuli/dHRF.1D dHRF"
        self.assertEqual(robustez.alternar_derivada(base + d, None, None), (base, "sin derivada temporal"))
        with self.assertRaisesRegex(ValueError, "inequívoca"):
            robustez.alternar_derivada(base + d + d, None, None)

    def test_no_derivar_un_diseno_sin_volumenes(self):
        with self.assertRaisesRegex(ValueError, "volúmenes"):
            glm.derivadas_temporales(None, [], 6, 5.0, 4, None, None)

    def test_verificacion_rechaza_tiempos_desplazados(self):
        x = np.array([[0.], [1.], [2.], [1.], [0.]])
        d = np.gradient(x, 2., axis=0)
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "X.nocensor.xmat.1D"
            np.savetxt(ruta, np.column_stack((x, d)), header='ColumnLabels = "tarea#0 ; dHRF[0]#0"')
            glm.verificar_derivadas(ruta, [{"lab": "tarea"}], x, d)
            with self.assertRaisesRegex(ValueError, "diseño final"):
                glm.verificar_derivadas(ruta, [{"lab": "tarea"}], x, np.roll(d, 1))

    def test_reporte_distingue_correccion_derivada_y_glm_anterior(self):
        with tempfile.TemporaryDirectory() as s:
            raiz = Path(s)
            img = raiz / "sintetica.nii.gz"
            nib.save(nib.Nifti1Image(np.arange(64, dtype=np.float32).reshape(4, 4, 4), np.eye(4)), img)
            def serie(nombre, **st):
                return dict(serie=nombre, dominio="motor", resumen=dict(
                    movimiento_medio_mm=0.1, fraccion_censurada=0., tsnr=80, slice_timing=st))
            corridas = [serie("Mano", corregido=False, motivo="sin orden", derivada_temporal={"condiciones": ["mano"]}),
                        serie("Pie", corregido=True, fuente="JSON BIDS"),
                        serie("Labios", corregido=False, motivo="sin orden")]
            mapas = [dict(serie=c["serie"], dominio="motor", lab=c["serie"].lower(), nombre=c["serie"],
                          par=str(img)) for c in corridas]
            (raiz / "entrada.json").write_text(json.dumps(dict(mapas=mapas, resumenes=corridas)))
            reporte = Path(__file__).resolve().parents[1] / "pipeline" / "p5_reporte.py"
            r = subprocess.run([sys.executable, "-B", reporte, "--entradas", raiz / "entrada.json", "--anat", img,
                                "--parenquima", img, "--salida", raiz / "salida"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            notas = json.loads((raiz / "salida/datos/resumen.json").read_text())["qc_notas"]
            derivadas = [nota for nota in notas if "derivada temporal" in nota]
            self.assertEqual(len(derivadas), 1)
            self.assertIn("Mano", derivadas[0])
            self.assertTrue(any("Pie" in nota and "corregido con JSON BIDS" in nota for nota in notas))

    @unittest.skipUnless(all(shutil.which(cmd, path=ENV["PATH"]) for cmd in
                             ("3dDeconvolve", "timing_tool.py", "afni_proc.py")), "Requiere AFNI")
    def test_afni_proc_solo_activa_derivadas_cuando_faltan_tiempos(self):
        """Genera el script de AFNI sin ejecutar el registro espacial en el volumen pequeño."""
        class ScriptListo(Exception):
            pass
        with tempfile.TemporaryDirectory() as s:
            raiz = Path(s)
            anat, func = raiz / "sub-01/anat", raiz / "sub-01/func"
            anat.mkdir(parents=True)
            func.mkdir()
            a = np.diag([2., 2., 2., 1.])
            t1 = np.random.default_rng(6).standard_normal((12, 12, 7)).astype(np.float32)
            nib.save(nib.Nifti1Image(t1, a), anat / "sub-01_T1w.nii.gz")
            bol = nib.Nifti1Image(np.repeat(t1[..., None], 96, axis=3), a)
            bol.header.set_zooms((2., 2., 2., 2.5))
            bol.header.set_xyzt_units("mm", "sec")
            nib.save(bol, func / "sub-01_task-motor_bold.nii.gz")
            (raiz / "task-motor_events.tsv").write_text("onset\tduration\ttrial_type\n"
                                                        "10\t15\tmano\n65\t15\tmano\n120\t15\tmano\n")
            np.savetxt(raiz / "fisio.1D", np.random.default_rng(5).standard_normal((96, 2)))
            for conocido in (True, False):
                out = raiz / str(conocido)
                meta = {"SliceTiming": [i * .2 for i in range(7)]} if conocido else {}
                (raiz / "task-motor_bold.json").write_text(json.dumps(meta))
                def generar(cmd, log, env):
                    if cmd.startswith("3dToutcount"):
                        np.savetxt(out / "sub-01/outcount_crudo.1D", [.2, .3] + [0.] * 94)
                        return
                    script = (out / "sub-01/afni_proc.tcsh").read_text().replace(" -execute", "")
                    r = subprocess.run(["tcsh", "-f"], input=script, cwd=s, env=env, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    raise ScriptListo()
                argv = ["fmri_tareas.py", "--bids", s, "--sub", "01", "--task", "motor", "--out", str(out),
                        "--retroicor", str(raiz / "fisio.1D")]
                with self.subTest(conocido=conocido), patch.object(sys, "argv", argv), patch.object(glm, "sh", generar):
                    with self.assertRaises(ScriptListo):
                        glm.main()
                    proc = (out / "sub-01/proc.afni").read_text()
                    self.assertEqual("3dTshift " in proc, conocido)
                    self.assertEqual("-ortvec stimuli/dHRF.1D dHRF" in proc, not conocido)
                    self.assertIn("-ortvec stimuli/retroicor.1D retroicor", proc)
                    self.assertEqual(np.loadtxt(out / "sub-01/stim/retroicor.1D").shape, (94, 2))
                    if not conocido:
                        self.assertEqual(np.loadtxt(out / "sub-01/stim/dHRF.1D").shape, (94,))

    @unittest.skipUnless(all(shutil.which(cmd, path=ENV["PATH"]) for cmd in
                             ("3dDeconvolve", "timing_tool.py", "3dREMLfit", "3dinfo")), "Requiere AFNI")
    def test_afni_con_dummies_censura_control_activo_y_fisiologia(self):
        """Un bloque de duración constante y uno variable; amplitud y derivada independientes."""
        with tempfile.TemporaryDirectory() as s:
            raiz = Path(s)
            (raiz / "stimuli").mkdir()
            def ejecutar(*args):
                r = subprocess.run(args, cwd=s, env=ENV, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                return r.stdout

            (raiz / "tarea.1D").write_text("10 60 110 160\n")
            (raiz / "control.1D").write_text("35:15 85:17 135:20 185:15 230:14\n")
            conds = [{"tipo": "Tarea", "lab": "tarea", "dur": 15.0, "nombre": "Tarea"},
                     {"tipo": "Control", "lab": "control", "dur": None, "nombre": "Control"}]
            plan = glm.diseno.contrastes(conds)[0]
            x, d = glm.derivadas_temporales(s, conds, 98, 2.5, 2, ENV, raiz / "diseno.txt")
            self.assertEqual(x.shape, (96, 2))
            gradiente = np.gradient(x, 2.5, axis=0)
            self.assertGreater(abs(gradiente[:, 1].mean()), 1e-5)
            np.testing.assert_allclose(d, gradiente - gradiente.mean(axis=0))
            shutil.copyfile(raiz / "dHRF.1D", raiz / "stimuli/dHRF.1D")
            rng = np.random.default_rng(8)
            fisio = rng.standard_normal((96, 2))
            np.savetxt(raiz / "retroicor.1D", fisio)
            censura = np.ones(96, int)
            censura[[3, 8, 64]] = 0
            np.savetxt(raiz / "censor.1D", censura, fmt="%d")
            (raiz / "ajustado.1D").write_text("30:15 80:17 130:20 180:15 225:14\n")
            base = ("3dDeconvolve -nodata 96 2.5 -polort 2 -censor censor.1D "
                    "-ortvec retroicor.1D retroicor -num_stimts 2 "
                    "-stim_times 1 '1D: 5 55 105 155' 'BLOCK(15,1)' -stim_label 1 tarea "
                    "-stim_times_AM1 2 ajustado.1D 'dmBLOCK(1)' -stim_label 2 control "
                    "-gltsym 'SYM: +tarea -control' -glt_label 1 tarea_vs_control")
            con = base + " -ortvec stimuli/dHRF.1D dHRF"
            ejecutar(*shlex.split(con), "-x1D", "X.xmat.1D", "-x1D_uncensored", "X.nocensor.xmat.1D", "-x1D_stop")
            glm.verificar_derivadas(raiz / "X.nocensor.xmat.1D", conds, x, d)
            self.assertEqual(np.loadtxt(raiz / "X.xmat.1D").shape, (93, 9))
            sin, _ = robustez.alternar_derivada(con, s, s)
            self.assertEqual(sin, base)
            ejecutar(*shlex.split(sin), "-x1D", "sin.xmat.1D", "-x1D_uncensored", "X.nocensor.xmat.1D", "-x1D_stop")
            self.assertEqual(np.loadtxt(raiz / "sin.xmat.1D").shape, (93, 7))
            with tempfile.TemporaryDirectory() as alterna:
                alternativo, etiqueta = robustez.alternar_derivada(sin, s, alterna)
                self.assertEqual(etiqueta, "con derivada temporal")
                ejecutar(*shlex.split(alternativo), "-x1D", "otra.xmat.1D", "-x1D_stop")
                np.testing.assert_allclose(np.loadtxt(raiz / "X.xmat.1D"), np.loadtxt(raiz / "otra.xmat.1D"))

            # La señal sintética incluye una contribución de ambas derivadas y del ruido fisiológico.
            # El contraste tarea menos control debe conservar los pesos de amplitud 3 - 1.
            y = 100 + x @ [3., 1.] + d @ [-2., 2.] + fisio @ [.4, .2]
            y = y + rng.normal(0, .01, (3, 3, 3, 96))
            img = nib.Nifti1Image(y.astype(np.float32), np.diag([2., 2., 2., 1.]))
            img.header.set_zooms((2., 2., 2., 2.5))
            img.header.set_xyzt_units("mm", "sec")
            nib.save(img, raiz / "sintetico.nii.gz")
            ejecutar("3dREMLfit", "-input", "sintetico.nii.gz", "-matrix", "X.xmat.1D", "-tout",
                     "-Rbuck", "stats.nii.gz")
            etiquetas = ejecutar("3dinfo", "-label", "stats.nii.gz").strip().split("|")
            self.assertIn(plan["subbrick"], etiquetas)
            indice = etiquetas.index(plan["subbrick"].replace("_Tstat", "_Coef"))
            estimado = nib.load(raiz / "stats.nii.gz").get_fdata()[..., indice]
            np.testing.assert_allclose(estimado, 2., atol=.05)


if __name__ == "__main__":
    unittest.main()
