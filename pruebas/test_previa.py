"""Pruebas del editor pre-BOLD y del transporte explícito de una máscara al nuevo T1.

Sólo se generan volúmenes sintéticos y cabeceras DICOM en un directorio temporal.
ELOCUENTE_PRUEBA_FSL=1 habilita el registro real con FLIRT.
"""
import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import nibabel as nib
import numpy as np

from pipeline import previa
from pipeline import topografia_lesion as t


def decodificar(valor, forma):
    return np.frombuffer(base64.b64decode(valor, validate=True), dtype=np.uint8).reshape(forma, order="F")


class RevisionRM(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)
        self.entradas = self.raiz / "entradas"
        self.entradas.mkdir()
        self.afin = np.diag([2., 2., 2., 1.])
        self.afin[:3, 3] = (-55, -61, -53)
        x, y, z = np.indices((56, 62, 54))
        elipsoide = ((x - 28) / 22)**2 + ((y - 30) / 24)**2 + ((z - 26) / 21)**2
        self.cerebro = elipsoide < 1
        textura = 110 + 14*np.cos(.45*x + .2*y) + 20*np.sin(.32*y + .3*z) + 6*np.cos(.8*z)
        textura[(x-17)**2 + (y-25)**2 + (z-20)**2 < 55] += 95
        self.t1 = np.where(self.cerebro, textura, 0).astype(np.float32)
        self.m = (x-31)**2 + (y-37)**2 + (z-18)**2 < 13
        self.flair = 10 + self.t1 * .8 + 100*self.m
        self.brain = nib.Nifti1Image(self.t1, self.afin)
        self.archivo = self.entradas / "anterior" / "1.eloc"
        self.archivo.parent.mkdir()
        self.correccion = self.entradas / "correccion" / "1.bin"
        self.correccion.parent.mkdir()

    def preparar(self, nombre, t1=None):
        trabajo = self.raiz / nombre
        trabajo.mkdir()
        dato = self.t1 if t1 is None else t1
        t._guardar(dato, self.afin, trabajo / "brain.nii.gz")
        t._guardar(dato, self.afin, trabajo / "t1.nii.gz")
        t._guardar(self.flair, self.afin, trabajo / "flair.nii.gz")
        return trabajo

    def previo(self):
        # Los mismos campos que guarda escritorio/revision_rm.js, sin otras series.
        ed = previa.editor(self.brain, {"flair": nib.Nifti1Image(self.flair, self.afin)}, self.m, "local")
        return {"version": "elocuente-rm-1", "t1": ed["series"]["t1"],
                **{k: ed[k] for k in ("dim", "paso", "origen", "mascara")}}

    def test_editor_uint8_y_orden_de_memoria_del_visor(self):
        e = previa.editor(self.brain, {"flair": nib.Nifti1Image(self.flair, self.afin)}, self.m, "huella")
        self.assertEqual(e["origen"], [-55, -61, -53])
        self.assertEqual(e["dim"], list(self.m.shape))
        self.assertEqual(e["paso"], 2)
        self.assertEqual(e["huella"], "huella")
        np.testing.assert_array_equal(decodificar(e["mascara"], e["dim"]), self.m)
        np.testing.assert_array_equal(decodificar(e["cerebro"], e["dim"]), self.cerebro)
        for serie in e["series"].values():
            self.assertFalse(decodificar(serie, e["dim"])[~self.cerebro].any())
        # En el editor JS, x avanza más deprisa que y y z.
        indice = 31 + 56*(37 + 62*18)
        self.assertEqual(base64.b64decode(e["mascara"])[indice], 1)

    def test_editor_rechaza_fuera_de_rejilla(self):
        otro = self.afin.copy()
        otro[2, 3] += 2
        with self.assertRaises(t.Bloqueado):
            previa.editor(self.brain, {"flair": nib.Nifti1Image(self.flair, otro)}, self.m, "huella")

    def test_dibujo_manual_recalculo_y_cambio_de_serie(self):
        def ejecutar(trabajo, opciones):
            r = t._resultado()
            with patch.object(previa, "alinear", return_value=nib.load(trabajo/"flair.nii.gz")):
                m = previa.segmentar(self.raiz, trabajo, self.brain, opciones, {}, 0, r, ("t1", "flair"))
            return r, m

        opciones = {"metodo": "manual", "extraccion": "bet"}
        inicial, sin_mascara = ejecutar(self.preparar("original"), opciones)
        self.assertIsNone(sin_mascara)
        self.assertEqual(inicial["estado"], "dibujo_manual")
        self.assertEqual(inicial["codigo"], "revision_necesaria")
        self.assertFalse(any(base64.b64decode(inicial["editor"]["mascara"])))
        self.assertFalse(inicial["propuestas"])
        opciones["huella"] = inicial["editor"]["huella"]
        self.correccion.write_bytes(self.m.astype(np.uint8).tobytes(order="F"))
        trabajo = self.preparar("edicion")
        r, mascara = ejecutar(trabajo, opciones)
        self.assertEqual(r["origen"], "manual")
        self.assertEqual(r["editor"]["huella"], opciones["huella"])
        np.testing.assert_array_equal(mascara, self.m)
        np.testing.assert_array_equal(nib.load(trabajo/"lesion/lesion.nii.gz").get_fdata(), self.m)
        cambiado = self.preparar("otra_rm")
        t._guardar(self.flair + 1, self.afin, cambiado/"flair.nii.gz")
        with self.assertRaisesRegex(t.Bloqueado, "correccion"):
            ejecutar(cambiado, opciones)
        self.assertFalse((cambiado/"lesion/lesion.nii.gz").exists())

    def test_edicion_multimodal_retira_subregiones_anteriores(self):
        roles = ("t1", "flair", "t1c", "t2")
        def repetir(nombre, ajustes):
            trabajo = self.preparar(nombre)
            t._guardar(self.t1 * 2, self.afin, trabajo / "t1c.nii.gz")
            t._guardar(self.flair * .9, self.afin, trabajo / "t2.nii.gz")
            r = t._resultado()
            def alineada(rol, *args):
                return nib.load(trabajo / (rol + ".nii.gz"))
            with patch.object(previa, "alinear", side_effect=alineada):
                previa.segmentar(self.raiz, trabajo, self.brain, ajustes, {}, 0, r, roles)
            return r

        def predecir(t1, t1c, t2, flair, cerebro, salida, **kwargs):
            t._guardar(self.m.astype(np.uint8), self.afin, salida / "lesion.nii.gz")
            t._guardar(self.m.astype(np.uint8)*2, self.afin, salida / "subregiones.nii.gz")
            return {"estado": "borrador", "metodo": "red de prueba", "fuente": "fantoma",
                    "dispositivo": "cuda", "prediccion_s": 1.25, "segundos": 2.75, "reintento_cpu": False,
                    "volumetria": "conteo", "regiones": [{"codigo": 2}]}

        opciones = {"metodo": "glioma_adulto_previo"}
        with patch("pipeline.tumor_multimodal.segmentar", side_effect=predecir) as modelo:
            primera = repetir("multimodal", opciones)
            self.assertEqual(primera["subregiones"], [{"codigo": 2}])
            t._tiempos_plan(primera, 0)
            self.assertIn("registro_series_s", primera["tiempos"])
            self.assertTrue(any("GPU (CUDA)" in f and "2.75 s" in f and "1.25 s" in f for f in primera["fuentes"]))
            opciones["huella"] = primera["editor"]["huella"]
            corregida = np.roll(self.m, 2, axis=0)
            self.correccion.write_bytes(corregida.astype(np.uint8).tobytes(order="F"))
            actual = repetir("corregida", opciones)
            modelo.assert_called_once()
        self.assertEqual(actual["origen"], "editada")
        self.assertNotIn("nnunet", actual["tiempos"])
        self.assertNotIn("subregiones", actual)
        self.assertFalse((self.raiz / "corregida/lesion/subregiones.nii.gz").exists())
        np.testing.assert_array_equal(decodificar(actual["editor"]["mascara"], self.m.shape), corregida)

    def test_rechaza_correcciones_incompatibles(self):
        datos = self.m.astype(np.uint8).tobytes(order="F")
        casos = {
            "huella": (datos, "otra"),
            "incompleta": (datos[:-1], "igual"),
            "vacia": (bytes(len(datos)), "igual"),
            "extracerebral": (bytes([1]) + datos[1:], "igual"),
            "multiclase": ((self.m.astype(np.uint8)*2).tobytes(order="F"), "igual"),
        }
        for causa, (contenido, valor) in casos.items():
            with self.subTest(causa=causa):
                self.correccion.write_bytes(contenido)
                with self.assertRaisesRegex(t.Bloqueado, "correccion"):
                    previa.corregida(self.correccion, self.cerebro, "igual", valor)
        enlace = self.raiz / "atajo.bin"
        enlace.symlink_to(self.correccion)
        self.correccion.write_bytes(datos)
        with self.assertRaisesRegex(t.Bloqueado, "correccion"):
            previa.corregida(enlace, self.cerebro, "igual", "igual")
        with self.assertRaisesRegex(t.Bloqueado, "segmentacion_no_utilizable"):
            previa.comprobar_mascara(self.cerebro, self.cerebro, [])

    def test_archivo_eloc_solo_t1_y_mascara(self):
        contenido = self.previo()
        self.assertEqual(set(contenido), {"version", "t1", "dim", "paso", "origen", "mascara"})
        self.archivo.write_text(json.dumps(contenido))
        a, m, afin = previa.cargar_previa(self.archivo)
        self.assertEqual(a.dtype, np.uint8)
        np.testing.assert_array_equal(a > 0, self.cerebro)
        np.testing.assert_array_equal(m, self.m)
        np.testing.assert_array_equal(afin, self.afin)

    def test_eloc_invalido_no_deja_mascara_utilizable(self):
        p = self.previo()
        opciones = [
            {"version": "desconocida"}, {"paso": 1}, {"dim": [16,16,16]}, {"dim": [0, 62, 54]},
            {"origen": ["nan", 0, 0]}, {"mascara": "?"}, {"mascara": previa.codificar(self.m*2)},
            {"t1": previa.codificar(np.zeros_like(self.m))}, {"mascara": previa.codificar(~self.cerebro)},
        ]
        trabajo = self.preparar("invalido")
        for modificaciones in opciones:
            with self.subTest(campo=next(iter(modificaciones))):
                self.archivo.write_text(json.dumps({**p, **modificaciones}))
                with patch.object(t, "_ejecutar") as proceso:
                    with self.assertRaisesRegex(t.Bloqueado, "anterior"):
                        previa.registrar(self.archivo, trabajo, self.brain, {}, 0, t._resultado())
                    proceso.assert_not_called()
        self.assertFalse((trabajo/"resultado.nii").exists())

    def test_registro_con_reflexion_o_perdida_de_mascara_no_se_acepta(self):
        self.archivo.write_text(json.dumps(self.previo()))
        for caso in ("reflexion", "perdida"):
            with self.subTest(caso=caso):
                trabajo = self.preparar(caso)
                mat = np.eye(4)
                if caso == "reflexion":
                    mat[0,0] = -1
                m = self.m if caso == "reflexion" else np.zeros_like(self.m)
                np.savetxt(trabajo/"previa.mat", mat)
                t._guardar(m.astype(np.uint8), self.afin, trabajo/"mascara.nii.gz")
                t._guardar(self.t1, self.afin, trabajo/"ajustada.nii.gz")
                r = t._resultado()
                with patch.object(t, "_ejecutar"), self.assertRaisesRegex(t.Bloqueado, "anterior"):
                    previa.registrar(self.archivo, trabajo, self.brain, {}, 0, r)
                self.assertNotIn("mascara_nii", r)
                self.assertNotIn("editor", r)

    def test_cuatro_series_dicom_mismo_estudio_paciente_y_emisor(self):
        pyh = Path(os.environ.get("SUITE_PYH", Path.home()/"venvs/hdlab/bin/python"))
        if not pyh.is_file():
            self.skipTest("Se necesita el entorno pydicom de la suite")
        roles = ("t1", "flair", "t1c", "t2")
        # Sólo se inspeccionan las cabeceras antes de convertir, sin datos de personas.
        script = r"""
from pathlib import Path
import sys
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, MRImageStorage, generate_uid
raiz=Path(sys.argv[1])
uid=generate_uid()
series=[generate_uid() for _ in range(4)]
for i,rol in enumerate(('t1','flair','t1c','t2')):
    carpeta=raiz/rol
    carpeta.mkdir()
    for cambio in (['ok','persona','emisor','estudio','repetida'] if rol=='t2' else ['ok']):
        meta=FileMetaDataset()
        meta.TransferSyntaxUID=ExplicitVRLittleEndian
        meta.MediaStorageSOPClassUID=MRImageStorage
        meta.MediaStorageSOPInstanceUID=generate_uid()
        ruta=carpeta/'1.dcm' if cambio=='ok' else raiz/(cambio+'.dcm')
        d=FileDataset(str(ruta),{},file_meta=meta,preamble=b'\0'*128)
        d.StudyInstanceUID=generate_uid() if cambio=='estudio' else uid
        d.SeriesInstanceUID=series[2 if cambio=='repetida' else i]
        d.PatientID='FANTOMA_B' if cambio=='persona' else 'FANTOMA_A'
        d.IssuerOfPatientID='CENTRO_B' if cambio=='emisor' else 'CENTRO_A'
        d.save_as(str(ruta))
"""
        subprocess.run([pyh, "-B", "-c", script, str(self.entradas)], check=True, capture_output=True)
        def validar():
            return t._validar_estudio(self.raiz, os.environ, time.monotonic()+30, roles)

        self.assertTrue(validar())
        cuarto = self.entradas/"t2/1.dcm"
        for cambio in ("persona", "emisor", "estudio", "repetida"):
            with self.subTest(cambio=cambio):
                cuarto.write_bytes((self.entradas/(cambio+".dcm")).read_bytes())
                with self.assertRaisesRegex(t.Bloqueado, "estudios_incompatibles"):
                    validar()
        cuarto.unlink()
        t._guardar(self.flair, self.afin, self.entradas/"t2/1.nii.gz")
        self.assertFalse(validar())  # El NIfTI carece de la identidad DICOM comprobable.

    @unittest.skipUnless(os.environ.get("ELOCUENTE_PRUEBA_FSL") == "1", "Registro FLIRT optativo")
    def test_flirt_con_traslacion_real_solo_propone_revision(self):
        # El T1 actual desplaza la anatomía respecto al previo en los tres ejes.
        desplazamiento = (2, -3, 1)
        nuevo = np.roll(self.t1, desplazamiento, axis=(0, 1, 2))
        esperado = np.roll(self.m, desplazamiento, axis=(0, 1, 2))
        trabajo = self.preparar("t1_actual", nuevo)
        contenido = self.previo()
        contenido["tractos"] = ["dato_ajeno"]
        contenido["mapas"] = ["dato_ajeno"]
        self.archivo.write_text(json.dumps(contenido))
        fsl = Path(os.environ.get("SUITE_FSL", os.environ.get("FSLDIR", Path.home()/"fsl")))
        env = dict(os.environ, FSLDIR=str(fsl), FSLOUTPUTTYPE="NIFTI_GZ", OMP_NUM_THREADS="2",
                   PATH=f"{fsl}/share/fsl/bin:{fsl}/bin:" + os.environ["PATH"])
        r = previa.registrar(self.archivo, trabajo, nib.load(trabajo/"brain.nii.gz"), env,
                             time.monotonic()+120, t._resultado())
        self.assertEqual(r["estado"], "registro_revision")
        self.assertEqual(r["codigo"], "revision_necesaria")
        self.assertTrue(r["revision_humana_obligatoria"])
        self.assertTrue(all(c["aceptado"] for c in r["controles"]))
        self.assertEqual(set(r["editor"]["series"]), {"t1", "previa"})
        self.assertFalse(r["regiones"] or r["propuestas"] or r["lesion"])
        self.assertNotIn("dato_ajeno", json.dumps(r))
        self.assertNotIn("escena3d", r)
        self.assertNotIn(str(self.raiz), json.dumps(r))
        im = nib.Nifti1Image.from_bytes(base64.b64decode(r["mascara_nii"], validate=True))
        np.testing.assert_allclose(im.affine, self.afin)
        mask = im.get_fdata() > 0
        np.testing.assert_array_equal(mask, decodificar(r["editor"]["mascara"], self.m.shape))
        self.assertFalse(np.any(mask & (nuevo == 0)))
        centro = np.argwhere(mask).mean(0)
        np.testing.assert_allclose(centro, np.argwhere(esperado).mean(0), atol=1)
        self.assertGreater(np.linalg.norm(centro - np.argwhere(self.m).mean(0)), 1)

    @unittest.skipUnless(os.environ.get("ELOCUENTE_PRUEBA_FSL") == "1", "Registro FLIRT optativo")
    def test_topografia_nuevo_t1_y_eloc_sin_flair_ni_bold(self):
        (self.entradas / "t1").mkdir()
        (self.entradas / "opciones").mkdir()
        (self.entradas / "opciones/1.json").write_text(json.dumps({"metodo": "registrada", "extraccion": "bet"}))
        self.archivo.write_text(json.dumps(self.previo()))
        nuevo = np.roll(self.t1, 2, axis=1)
        t._guardar(nuevo, self.afin, self.entradas / "t1/1.nii.gz")
        with patch.object(previa, "segmentar") as segmentar, patch.object(t, "exportar_escena") as escena:
            r = t.analizar_topografia(self.raiz, timeout_s=120)
            segmentar.assert_not_called()
            escena.assert_not_called()
        self.assertEqual(r["estado"], "registro_revision", (r["codigo"], r["controles"]))
        self.assertTrue(r["revision_humana_obligatoria"])
        self.assertNotIn("tractos", r)
        self.assertNotIn("mapas", r)
        mask = nib.Nifti1Image.from_bytes(base64.b64decode(r["mascara_nii"], validate=True))
        np.testing.assert_array_equal(mask.affine, self.afin)
        self.assertEqual(set(r["editor"]["series"]), {"t1", "previa"})
        self.archivo.write_text("{}")
        fallo = t.analizar_topografia(self.raiz, timeout_s=120)
        self.assertEqual((fallo["estado"], fallo["codigo"]), ("bloqueado", "anterior"))
        self.assertNotIn("mascara_nii", fallo)
        self.assertNotIn("editor", fallo)


if __name__ == "__main__":
    unittest.main()
