#!/usr/bin/env python3
"""Paso 4 de la suite: series DICOM para PACS y neuronavegación, en la geometría exacta del T1.

Genera dos series axiales con el mismo FrameOfReferenceUID (se fusionan solas con el T1 de origen
cuando éste se exporta con ese marco):
  1. «Fusión color» (Secondary Capture RGB con posición y orientación de cada corte): T1 en gris, mapas de
     activación en escala caliente desde el umbral, tractos en color fijo. Para leer en el PACS.
  2. «Navegación» (MR Image Storage, MONOCHROME2, 16 bit): el T1 con activación y tractos grabados a
     intensidad máxima. Es lo que importan Brainlab, StealthStation y similares, que no aceptan color.
Cada imagen lleva la leyenda «NO DIAGNÓSTICO - DEMOSTRACIÓN» mientras no haya validación local.

Uso: python p4_dicom.py --t1 T1.nii.gz --salida DIR --paciente "DEMO^DS000114" --id DEMO07 \
       --mapa Verbos=t_verbos.nii.gz:3.35 --mapa Dedos=t_dedos.nii.gz:3.35 \
       --tracto CST_izq=densidad_CST_izq.nii.gz ...
"""
import argparse
import datetime as dt
import os

import nibabel as nib
import numpy as np
import pydicom
from PIL import Image, ImageDraw, ImageFont
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid
from scipy.ndimage import binary_erosion, label, map_coordinates

SC = "1.2.840.10008.5.1.4.1.1.7"    # Secondary Capture Image Storage
MR = "1.2.840.10008.5.1.4.1.1.4"    # MR Image Storage
# Colores por tracto (RGB) y por mapa (escala caliente). El arqueado en naranja y el CST en azul, como en quirófano.
COLOR_TRACTO = {"CST": (80, 160, 255), "AF": (255, 150, 40), "OR": (120, 220, 120)}
LEYENDA = "NO DIAGNOSTICO - DEMOSTRACION"


def caliente(x):
    """0..1 -> rojo, naranja, amarillo."""
    x = np.clip(x, 0, 1)[..., None]
    return np.concatenate([np.full_like(x, 255), 80 + 175 * x, 40 * x], -1)


def remuestrear(ruta, ref):
    img = nib.load(ruta)
    d = np.asanyarray(img.dataobj).astype(np.float32).squeeze()
    if d.shape == ref.shape and np.allclose(img.affine, ref.affine, atol=1e-3):
        return d
    ijk = np.indices(ref.shape).reshape(3, -1).T
    m = np.linalg.inv(img.affine) @ ref.affine
    return map_coordinates(d, nib.affines.apply_affine(m, ijk).T, order=1, mode="constant").reshape(ref.shape)


def fuente(n):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",):
        if os.path.exists(f):
            return ImageFont.truetype(f, n)
    return ImageFont.load_default()


def base_ds(sop, meta_uid, paciente, pid, estudio_uid, serie_uid, for_uid, serie_n, desc, fecha):
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = sop
    meta.MediaStorageSOPInstanceUID = meta_uid
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.ImplementationClassUID = generate_uid()
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
    ds.SOPClassUID, ds.SOPInstanceUID = sop, meta_uid
    ds.PatientName, ds.PatientID = paciente, pid
    ds.PatientBirthDate, ds.PatientSex = "", ""
    ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.FrameOfReferenceUID = estudio_uid, serie_uid, for_uid
    ds.StudyDate = ds.SeriesDate = ds.ContentDate = fecha.strftime("%Y%m%d")
    ds.StudyTime = ds.SeriesTime = ds.ContentTime = fecha.strftime("%H%M%S")
    ds.StudyID, ds.AccessionNumber, ds.ReferringPhysicianName = "1", "", ""
    ds.Modality = "MR" if sop == MR else "OT"
    ds.Manufacturer = "Elocuente by RadCortex"
    ds.SeriesNumber, ds.SeriesDescription = serie_n, desc
    ds.StudyDescription = "fMRI y tractografia prequirurgica (demostracion)"
    ds.ImageType = ["DERIVED", "SECONDARY", "FUSION"]
    ds.BurnedInAnnotation = "YES"
    ds.PositionReferenceIndicator = ""
    return ds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--t1", required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--paciente", default="DEMO^ANONIMO"); ap.add_argument("--id", default="DEMO")
    ap.add_argument("--mapa", action="append", default=[], help="Nombre=ruta.nii.gz:umbral")
    ap.add_argument("--tracto", action="append", default=[], help="Nombre=densidad.nii.gz")
    ap.add_argument("--lesion", help="máscara de la lesión: contorno rojo sólo en la serie de color")
    ap.add_argument("--serie", type=int, default=9100)
    ap.add_argument("--cluster_mm3", type=float, default=160, help="clúster mínimo, igual que el reporte")
    a = ap.parse_args()

    ref = nib.as_closest_canonical(nib.load(a.t1))  # RAS: i->R, j->A, k->S
    t1 = np.asanyarray(ref.dataobj).astype(np.float32)
    cab = t1 > np.percentile(t1, 60)
    lo, hi = np.percentile(t1[cab], [0.5, 99.6])
    gris = np.clip((t1 - lo) / (hi - lo), 0, 1)

    rgb = np.repeat((gris * 255)[..., None], 3, -1)
    quemado = gris * 3000
    for m in a.mapa:
        nombre, resto = m.split("=", 1)
        ruta, umbral = resto.rsplit(":", 1)
        u = float(umbral)
        t = remuestrear(ruta, ref)
        sup = t > u
        etq, n = label(sup)
        if n:
            vol_vox = float(np.prod(ref.header.get_zooms()[:3]))
            tam = np.bincount(etq.ravel()) * vol_vox
            sup = (tam >= a.cluster_mm3)[etq] & sup
        tope = np.percentile(t[sup], 99) if sup.any() else u + 1
        c = caliente((t - u) / max(tope - u, 1e-3))
        rgb = np.where(sup[..., None], 0.35 * rgb + 0.65 * c, rgb)
        quemado = np.where(sup, 4095, quemado)
        print(f"mapa {nombre}: {int(sup.sum())} voxeles sobre t>{u}")
    for tr in a.tracto:
        nombre, ruta = tr.split("=", 1)
        d = remuestrear(ruta, ref) > 0.5
        color = np.array(COLOR_TRACTO.get(nombre.split("_")[0], (230, 230, 230)), np.float32)
        rgb = np.where(d[..., None], 0.25 * rgb + 0.75 * color, rgb)
        quemado = np.where(d, 4095, quemado)
        print(f"tracto {nombre}: {int(d.sum())} voxeles")
    if a.lesion:
        # Contorno axial (no se graba en la serie de navegación: ahí todo va a la misma intensidad que la activación).
        les = remuestrear(a.lesion, ref) > 0.5
        borde = les & ~binary_erosion(les, structure=np.ones((3, 3, 1), bool))
        rgb = np.where(borde[..., None], np.array([235, 45, 45], np.float32), rgb)
        print(f"lesión: {int(les.sum())} voxeles")
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    quemado = np.clip(quemado, 0, 4095).astype(np.uint16)

    # Geometría DICOM (LPS) a partir del afín RAS canónico.
    A = ref.affine
    lps = np.diag([-1, -1, 1, 1]) @ A
    # Convención radiológica en pantalla: columna 0 = derecha del paciente, fila 0 = anterior.
    # Píxel [fila r, columna c] = voxel (i = nx-1-c, j = ny-1-r); el primer píxel es el voxel (nx-1, ny-1, k).
    fila = -lps[:3, 0] / np.linalg.norm(lps[:3, 0])
    col = -lps[:3, 1] / np.linalg.norm(lps[:3, 1])
    dx, dy, dz = [float(np.linalg.norm(A[:3, k])) for k in range(3)]
    nx, ny = t1.shape[:2]
    estudio, for_uid = generate_uid(), generate_uid()
    fecha = dt.datetime.now()
    F = fuente(max(9, t1.shape[0] // 22))
    hechos = []
    for tipo, sop, desc, n in (("color", SC, "Elocuente fusion fMRI+tractos (demo)", a.serie),
                               ("navegacion", MR, "Elocuente navegacion T1+fMRI+tractos (demo)", a.serie + 1)):
        carpeta = os.path.join(a.salida, f"{n}_{tipo}")
        os.makedirs(carpeta, exist_ok=True)
        serie = generate_uid()
        for k in range(t1.shape[2]):
            uid = generate_uid()
            ds = base_ds(sop, uid, a.paciente, a.id, estudio, serie, for_uid, n, desc, fecha)
            pos = nib.affines.apply_affine(lps, [nx - 1, ny - 1, k])
            ds.ImagePositionPatient = [round(float(v), 4) for v in pos]
            ds.ImageOrientationPatient = [round(float(v), 6) for v in np.r_[fila, col]]
            ds.PixelSpacing = [dy, dx]          # [espaciado entre filas, entre columnas]
            ds.SliceThickness = dz
            ds.SliceLocation = round(float(pos[2]), 4)
            ds.InstanceNumber = k + 1
            if tipo == "color":
                plano = np.ascontiguousarray(rgb[::-1, ::-1, k].transpose(1, 0, 2))
                im = Image.fromarray(plano)
                ImageDraw.Draw(im).text((4, 2), LEYENDA, font=F, fill=(255, 255, 0))
                plano = np.asarray(im)
                ds.SamplesPerPixel, ds.PhotometricInterpretation, ds.PlanarConfiguration = 3, "RGB", 0
                ds.BitsAllocated = ds.BitsStored = 8
                ds.HighBit, ds.PixelRepresentation = 7, 0
                ds.ConversionType = "WSD"
            else:
                plano = np.ascontiguousarray(quemado[::-1, ::-1, k].T)
                im = Image.fromarray((plano / 16).astype(np.uint8))
                ImageDraw.Draw(im).text((4, 2), LEYENDA, font=F, fill=255)
                marca = np.asarray(im) == 255
                plano = np.where(marca, 4095, plano).astype(np.uint16)
                ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
                ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
                ds.WindowCenter, ds.WindowWidth = 2048, 4096
                ds.ScanningSequence, ds.SequenceVariant, ds.ScanOptions, ds.MRAcquisitionType = "RM", "NONE", "", "3D"
                ds.RepetitionTime = ds.EchoTime = 0
                ds.EchoTrainLength = 1
            ds.Rows, ds.Columns = plano.shape[:2]
            ds.PixelData = plano.tobytes()
            ds.save_as(os.path.join(carpeta, f"IM{k + 1:04d}.dcm"), enforce_file_format=True)
        hechos.append((n, tipo, t1.shape[2]))
        print(f"serie {n} {tipo}: {t1.shape[2]} cortes en {carpeta}")


if __name__ == "__main__":
    main()
