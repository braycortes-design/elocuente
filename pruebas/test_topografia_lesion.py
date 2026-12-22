"""Pruebas sintéticas; ELOCUENTE_PRUEBA_FSL=1 activa FSL/p8 reales.

La integración usa una plantilla pública local y FLAIR simulado. No valida
precisión clínica ni busca datos de pacientes.
"""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import nibabel as nib
import numpy as np

from pipeline import topografia_lesion as t


class Topografia(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory(prefix="elocuente_test_topografia_")
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)
        self.afin = np.diag([2., 2., 2., 1.]); self.afin[:3, 3] = [-32, -32, -32]

    def guardar(self, ruta, datos=None, afin=None):
        ruta.parent.mkdir(parents=True, exist_ok=True)
        if datos is None:
            datos = np.indices((32, 32, 32)).sum(axis=0).astype(np.float32) + 1
        t._guardar(datos, self.afin if afin is None else afin, ruta)
        return ruta

    def test_solapamiento_y_denominadores_reales(self):
        mask = np.zeros((10, 10, 10), bool); mask[1:3, 1:3, 1:3] = True
        atlas = np.zeros(mask.shape, np.int16)
        atlas[1:2, 1:3, 1:3] = 5; atlas[1:2, 3:5, 1:3] = 5
        lado, lesion, regiones = t._solapamientos(mask, atlas, np.ones(mask.shape), self.afin, np.ones(mask.shape, bool))
        self.assertEqual(lado, "izq")
        self.assertEqual(lesion["volumen_ml"], .064)
        self.assertEqual(lesion["sin_etiqueta_cortical_ml"], .032)
        self.assertEqual(regiones[0]["solapamiento_ml"], .032)
        self.assertEqual(regiones[0]["fraccion_lesion_pct"], 50)
        self.assertEqual(regiones[0]["fraccion_region_pct"], 50)
        self.assertEqual(t._propuestas(regiones)[0]["id"], "broca")

    def test_lado_proviene_del_atlas_registrado(self):
        mask = np.ones((3, 3, 3), bool)
        lado, _, regiones = t._solapamientos(mask, np.full(mask.shape, 117), np.full(mask.shape, 2), self.afin, mask)
        self.assertEqual(lado, "der")
        self.assertEqual(regiones[0]["atlas_codigo"], 17)
        self.assertEqual(regiones[0]["hemisferio"], "der")

    def test_bilateral_o_fuera_de_cobertura_se_bloquea(self):
        mask = np.ones((10, 10, 10), bool)
        lados = np.ones(mask.shape, np.uint8); lados[5:] = 2
        for mapa in (lados, np.zeros(mask.shape)):
            with self.assertRaises(t.Bloqueado):
                t._solapamientos(mask, np.zeros(mask.shape), mapa, self.afin, mask)

    def test_no_inventa_somatotopia_ni_hipocampo(self):
        self.assertEqual(t._propuestas([{"atlas_codigo": 7}]), [])
        self.assertEqual(t._propuestas([{"atlas_codigo": 34}]), [])

    def test_filtro_de_lado_no_oculta_componente_contralateral(self):
        x, y, z = np.indices((64, 64, 64))
        cerebro = (x - 31.5) ** 2 + (y - 31.5) ** 2 + (z - 31.5) ** 2 < 29 ** 2
        a = np.where(cerebro, 500 + 12 * z, 0).astype(np.float32)
        f = np.where(cerebro, 100 + .08 * a, 0).astype(np.float32)
        f[cerebro & (x < 32)] += 10
        seleccion = ((x - 17) ** 2 + (y - 34) ** 2 + (z - 34) ** 2 < 5.5 ** 2) & cerebro
        contralateral = ((x - 47) ** 2 + (y - 34) ** 2 + (z - 34) ** 2 < 5.5 ** 2) & cerebro
        f[seleccion] += 220
        brain = nib.Nifti1Image(a, self.afin)
        flair = nib.Nifti1Image(f, self.afin)
        lesion = nib.Nifti1Image(seleccion.astype(np.uint8), self.afin)
        self.assertEqual(t._componente_descartado_por_lateralidad(brain, flair), 0)
        controles = []
        t._validar_segmentacion(brain, flair, lesion, {"otros_componentes_ml": []}, controles)
        self.assertTrue(all(c["aceptado"] for c in controles))
        # p8 mantiene la máscara seleccionada y omite este foco al filtrar por
        # lado. La auditoría debe bloquear aunque otros_componentes_ml esté vacío.
        f[contralateral] += 220
        flair = nib.Nifti1Image(f, self.afin)
        controles = []
        with self.assertRaises(t.Bloqueado) as error:
            t._validar_segmentacion(brain, flair, lesion, {"otros_componentes_ml": []}, controles)
        self.assertEqual(error.exception.codigo, "segmentacion_no_utilizable")
        auditoria = next(c for c in controles if c["nombre"] == "componente_descartado_por_lateralidad_ml")
        self.assertGreaterEqual(auditoria["valor"], 1)
        self.assertFalse(auditoria["aceptado"])
        mensaje = t._resultado(error.exception.codigo)["mensaje"]
        for limite in ("medianas", "focos pequeños", "lado equivocado", "otro lado"):
            self.assertIn(limite, mensaje)

    def test_serie_nifti_ambigua(self):
        carpeta = self.raiz / "entrada"
        for nombre in ("0001.nii.gz", "0002.nii.gz"):
            self.guardar(carpeta / nombre)
        with self.assertRaises(t.Bloqueado) as e:
            t._entrada(carpeta, self.raiz / "t1.nii.gz", os.environ, time.monotonic() + 10)
        self.assertEqual(e.exception.codigo, "serie_ambigua")

    def test_nifti_no_copia_metadatos(self):
        carpeta = self.raiz / "entrada"; p = self.guardar(carpeta / "0001.nii.gz")
        img = nib.load(p); img.header["descrip"] = b"IDENTIFICADOR_SINTETICO_NO_EXPORTAR"; nib.save(img, p)
        t._entrada(carpeta, self.raiz / "t1.nii.gz", os.environ, time.monotonic() + 10)
        limpio = nib.load(self.raiz / "t1.nii.gz")
        self.assertEqual(bytes(limpio.header["descrip"]).rstrip(b"\0"), b"")
        self.assertEqual(limpio.header.get_xyzt_units()[0], "mm")

    def test_4d_y_orientacion_contradictoria(self):
        p = self.guardar(self.raiz / "cuatro.nii.gz", np.ones((20, 20, 20, 2), np.float32))
        with self.assertRaises(t.Bloqueado): t._imagen(p)
        p = self.guardar(self.raiz / "orientacion.nii.gz")
        img = nib.load(p); q = self.afin.copy(); q[0, 3] += 50; img.set_sform(q, 1); nib.save(img, p)
        with self.assertRaises(t.Bloqueado): t._imagen(p)

    def test_limites_antes_de_cargar_voxeles(self):
        carpeta = self.raiz / "grande"; carpeta.mkdir()
        with open(carpeta / "0001.nii", "wb") as f: f.truncate(2 * 1024 ** 3 + 1)
        with self.assertRaises(t.Bloqueado) as e: t._archivos_entrada(carpeta)
        self.assertEqual(e.exception.codigo, "entrada_excesiva")

    def test_errores_privados_no_cruzan_api(self):
        with patch.object(t, "_entorno", side_effect=RuntimeError("NO_EXPORTAR_RUTA_NI_CLAVE")):
            r = t.analizar_topografia(self.raiz)
        self.assertEqual(r["estado"], "bloqueado"); self.assertEqual(r["regiones"], [])
        self.assertNotIn("NO_EXPORTAR", json.dumps(r)); json.dumps(r, allow_nan=False)

    def test_registro_de_ruido_se_rechaza(self):
        rng = np.random.default_rng(20)
        a = nib.Nifti1Image(rng.random((30, 30, 30)).astype(np.float32), self.afin)
        b = nib.Nifti1Image(rng.random((30, 30, 30)).astype(np.float32), self.afin)
        with self.assertRaises(t.Bloqueado): t._validar_registro(a, b, np.eye(4), [])

    def test_cli_un_solo_json(self):
        p = subprocess.run([sys.executable, str(Path(t.__file__)), str(self.raiz), "--timeout", "0"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(p.stdout)["codigo"], "tiempo_agotado")
        self.assertEqual(p.stderr, ""); self.assertNotIn(str(self.raiz), p.stdout)

    def crear_dicom(self):
        pyh = Path(os.environ.get("SUITE_PYH", str(Path.home() / "venvs/hdlab/bin/python")))
        if not pyh.is_file() or not shutil.which("dcm2niix"):
            self.skipTest("Se requiere dcm2niix y el entorno pydicom de la suite")
        script = '''
import sys
from pathlib import Path
import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, MRImageStorage, generate_uid
raiz=Path(sys.argv[1]); estudio=generate_uid(); marco=generate_uid()
for rol in ('t1','flair'):
 carpeta=raiz/'entradas'/rol; carpeta.mkdir(parents=True); serie=generate_uid()
 for z in range(32):
  meta=FileMetaDataset(); meta.MediaStorageSOPClassUID=MRImageStorage
  meta.MediaStorageSOPInstanceUID=generate_uid(); meta.TransferSyntaxUID=ExplicitVRLittleEndian
  d=FileDataset(str(carpeta/f'{z+1:04d}.dcm'),{},file_meta=meta,preamble=b'\\0'*128)
  d.SOPClassUID=MRImageStorage; d.SOPInstanceUID=meta.MediaStorageSOPInstanceUID
  d.StudyInstanceUID=estudio; d.SeriesInstanceUID=serie; d.FrameOfReferenceUID=marco
  d.PatientName='SYNTHETIC'; d.PatientID='SYNTHETIC'; d.Modality='MR'
  d.SeriesNumber=1 if rol=='t1' else 2; d.InstanceNumber=z+1; d.SeriesDescription='SYNTHETIC'
  d.Rows=32; d.Columns=32; d.PixelSpacing=[2,2]; d.SliceThickness=2; d.SpacingBetweenSlices=2
  d.ImageOrientationPatient=[-1,0,0,0,-1,0]; d.ImagePositionPatient=[32,32,-32+2*z]
  d.ImageType=['ORIGINAL','PRIMARY','M','ND']; d.MRAcquisitionType='3D'
  d.RepetitionTime=2000; d.EchoTime=5; d.FlipAngle=10
  d.SamplesPerPixel=1; d.PhotometricInterpretation='MONOCHROME2'; d.BitsAllocated=16
  d.BitsStored=16; d.HighBit=15; d.PixelRepresentation=0; d.RescaleIntercept=0; d.RescaleSlope=1
  filas,columnas=np.indices((32,32))
  d.PixelData=(filas*3+columnas*2+z*7+1).astype('<u2').tobytes()
  d.save_as(d.filename,enforce_file_format=True)
'''
        subprocess.run([str(pyh), "-B", "-c", script, str(self.raiz)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return pyh

    def test_dicom_sintetico_conversion_real(self):
        self.crear_dicom()
        self.assertTrue(t._validar_estudio(self.raiz, os.environ, time.monotonic() + 45))
        formato = t._entrada(self.raiz / "entradas/t1", self.raiz / "t1.nii.gz", os.environ, time.monotonic() + 45)
        imagen = nib.load(self.raiz / "t1.nii.gz")
        self.assertEqual(formato, "DICOM"); self.assertEqual(imagen.shape, (32, 32, 32))
        self.assertEqual(nib.aff2axcodes(imagen.affine), ("R", "A", "S"))
        self.assertTrue(np.allclose(imagen.affine, self.afin))
        x, y, z = np.indices((32, 32, 32))
        self.assertTrue(np.allclose(imagen.get_fdata(), x * 2 + y * 3 + z * 7 + 1))

    def test_dicom_otro_paciente_o_estudio_bloquea(self):
        pyh = self.crear_dicom()
        codigo = "import sys,pydicom;from pathlib import Path;from pydicom.uid import generate_uid;u=generate_uid();[(lambda d,p:(setattr(d,'StudyInstanceUID',u),d.save_as(p,enforce_file_format=True)))(pydicom.dcmread(p),p) for p in Path(sys.argv[1]).glob('*.dcm')]"
        subprocess.run([str(pyh), "-B", "-c", codigo, str(self.raiz / "entradas/flair")], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with self.assertRaises(t.Bloqueado) as e: t._validar_estudio(self.raiz, os.environ, time.monotonic() + 45)
        self.assertEqual(e.exception.codigo, "estudios_incompatibles")

    def test_dicom_paciente_distinto_en_un_corte_bloquea(self):
        pyh = self.crear_dicom()
        archivo = self.raiz / "entradas/flair/0001.dcm"
        codigo = "import sys,pydicom;d=pydicom.dcmread(sys.argv[1]);d.PatientID='OTRO_SINTETICO';d.save_as(sys.argv[1],enforce_file_format=True)"
        subprocess.run([str(pyh), "-B", "-c", codigo, str(archivo)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with self.assertRaises(t.Bloqueado) as e: t._validar_estudio(self.raiz, os.environ, time.monotonic() + 45)
        self.assertEqual(e.exception.codigo, "estudios_incompatibles")

    @unittest.skipUnless(os.environ.get("ELOCUENTE_PRUEBA_FSL") == "1", "Integración FSL optativa")
    def test_flujo_real_plantilla_y_flair_sintetico(self):
        fsl = Path(os.environ.get("SUITE_FSL", str(Path.home() / "fsl")))
        referencia = nib.load(fsl / "data/standard/MNI152_T1_2mm_brain.nii.gz")
        a = referencia.get_fdata(dtype=np.float32)
        xyz = nib.affines.apply_affine(referencia.affine, np.indices(a.shape).reshape(3, -1).T).reshape(*a.shape, 3)
        elipse = sum(((xyz[..., i] - c) / radio) ** 2 for i, (c, radio) in enumerate(((-35, 13), (-15, 14), (35, 14)))) < 1
        flair = np.where(a > 0, 80 + .08 * a, 0).astype(np.float32)
        # p8 presupone menor mediana contralateral. El fantoma satisface
        # explícitamente esa hipótesis; no es una medida de sensibilidad.
        flair[(xyz[..., 0] < 0) & (a > 0)] += 10
        flair[elipse & (a > 0)] += 250
        self.guardar(self.raiz / "entradas/t1/0001.nii.gz", a, referencia.affine)
        self.guardar(self.raiz / "entradas/flair/0001.nii.gz", flair, referencia.affine)
        resultado = t.analizar_topografia(self.raiz, timeout_s=600)
        self.assertEqual(resultado["estado"], "borrador_revision", {k: v for k, v in resultado.items() if k != "mosaico_png"})
        self.assertEqual(resultado["hemisferio"], "izq"); self.assertTrue(resultado["regiones"])
        png = base64.b64decode(resultado["mosaico_png"].split(",", 1)[1], validate=True)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(all(c["aceptado"] for c in resultado["controles"]))
        self.assertNotIn(str(self.raiz), json.dumps(resultado))
        if os.environ.get("ELOCUENTE_MOSAICO_PRUEBA"):
            Path(os.environ["ELOCUENTE_MOSAICO_PRUEBA"]).write_bytes(png)


if __name__ == "__main__":
    unittest.main()
