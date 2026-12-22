#!/usr/bin/env python3
"""Extracción cerebral local y segmentación cortical opcional para Elocuente.

Uso desde el Python de DIPY:
  python anatomia_individual.py --t1 T1.nii.gz --salida DIR --metodo auto
  python anatomia_individual.py --t1 T1.nii.gz --salida DIR --comparar --corteza

El T1 fija la rejilla de salida. --t1-original conserva el detalle de esa misma
adquisición antes de remuestrearla cuando se pide FastSurfer. Se usan pesos
locales. SUITE_DISPOSITIVO admite auto (preferir CUDA y reintentar en CPU),
cpu o cuda (obligatorio en las redes). BET siempre se ejecuta en CPU.
No se analiza el tumor ni se infiere la lateralización funcional.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import nibabel as nib
from nibabel.processing import resample_from_to
import numpy as np


def _ruta(variable, defecto):
    return Path(os.environ.get(variable) or defecto).expanduser()


def _ejecutar(cmd, temp, limite, cwd=None, **extra):
    env = dict(os.environ, PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               OMP_NUM_THREADS="6", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="6",
               MPLCONFIGDIR=str(temp / "matplotlib"), TMPDIR=str(temp),
               XDG_CACHE_HOME=str(temp / "cache"), **extra)
    env.pop("PYTHONPATH", None)
    subprocess.run(cmd, env=env, check=True, timeout=limite, cwd=cwd or temp,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _inferir(metodo, modo, t1, *parametros):
    """Se ejecuta dentro del Python de cada red. DIPY no necesita PyTorch."""
    import runpy

    temp = Path(os.environ["TMPDIR"])
    if metodo == "synthstrip":
        # Mantener NumPy 1.x y surfa de FreeSurfer al añadir PyTorch de otro entorno.
        extra = _ruta("SUITE_TORCH_SITE", "~/venvs/hdlab/lib/python3.12/site-packages")
        if extra.is_dir():
            if extra.parent.name != f"python{sys.version_info.major}.{sys.version_info.minor}":
                raise ValueError("Versiones de Python incompatibles")
            sys.path.append(str(extra))
    import torch

    try:
        disponible = modo != "cpu" and torch.cuda.is_available()
    except (OSError, RuntimeError):
        (temp / "intento_cuda").touch()
        raise
    dispositivo = "cpu"
    if disponible:
        dispositivo = "cuda"
        (temp / "intento_cuda").touch()
    elif modo == "cuda":
        raise RuntimeError("CUDA no disponible en el entorno del modelo.")

    # Confirmar el dispositivo de la primera convolución real. Una GPU visible
    # o la reserva de memoria para los pesos no garantizan que la red la use.
    def comprobar(capa, entradas, salida):
        if isinstance(capa, (torch.nn.Conv2d, torch.nn.Conv3d)):
            if salida.device.type != dispositivo:
                raise RuntimeError("La red cambió de dispositivo.")
            if dispositivo == "cuda":
                torch.cuda.synchronize()
            (temp / "dispositivo").write_text(dispositivo)
            gancho.remove()

    gancho = torch.nn.modules.module.register_module_forward_hook(comprobar)
    mascara = str(temp / "mascara.nii.gz")
    if metodo == "synthstrip":
        programa = Path(os.environ["FREESURFER_HOME"]) / "python/scripts/mri_synthstrip"
        sys.argv = [str(programa), "-i", t1, "-m", mascara, "-t", "4"]
        if dispositivo == "cuda":
            sys.argv.append("-g")
        runpy.run_path(sys.argv[0], run_name="__main__")
    elif metodo == "hdbet":
        # La API de una imagen usa los pesos locales, sin las descargas del CLI.
        from HD_BET.hd_bet_prediction import get_hdbet_predictor
        p = get_hdbet_predictor(use_tta=False, device=torch.device(dispositivo))
        torch.set_num_threads(6)
        io = p.plans_manager.image_reader_writer_class()
        x, props = io.read_images([t1])
        io.write_seg(p.predict_single_npy_array(x, props), mascara, props)
    elif metodo == "fastsurfer":
        sys.path.insert(0, str(_ruta("SUITE_FASTSURFER", "~/herramientas/FastSurfer-fs82")))
        sys.argv = ["FastSurferCNN.run_prediction", "--t1", t1, "--sid", "modelo", "--sd", str(temp),
                    "--device", dispositivo, "--viewagg_device", dispositivo, "--threads", "6",
                    "--batch_size", "4", "--vox_size", "1", *parametros]
        runpy.run_module("FastSurferCNN.run_prediction", run_name="__main__")


def _modelo(metodo, python, t1, temp, modo, limite, *parametros, **extra):
    """Un subproceso y una carpeta por intento, sin heredar salidas parciales."""
    fin = time.monotonic() + limite
    intento = modo
    while True:
        carpeta = temp / f"{metodo}-{intento}"
        carpeta.mkdir()
        if intento == "cpu":
            extra["CUDA_VISIBLE_DEVICES"] = ""
        cmd = [python, "-B", Path(__file__).resolve(), "--inferir", metodo, intento, t1, *parametros]
        restante = fin - time.monotonic()
        if restante <= 0:
            raise subprocess.TimeoutExpired(cmd, limite)
        try:
            _ejecutar(cmd, carpeta, restante, **extra)
            dispositivo = (carpeta / "dispositivo").read_text()
            if dispositivo not in ("cpu", "cuda") or intento not in ("auto", dispositivo):
                raise RuntimeError("No se pudo confirmar el dispositivo de la red.")
            return carpeta, dispositivo, intento != modo
        except (OSError, RuntimeError, subprocess.SubprocessError):
            if intento != "auto" or not (carpeta / "intento_cuda").exists():
                raise
            intento = "cpu"


def _tiempo(inicio, dispositivo, reintento):
    return {"dispositivo": dispositivo, "segundos": round(time.perf_counter() - inicio, 4),
            "reintento_cpu": reintento}


def _guardar(datos, ref, ruta):
    im = nib.Nifti1Image(datos, ref.affine)
    im.header.set_xyzt_units("mm")
    nib.save(im, ruta)


def _leer_t1(ruta):
    im = nib.load(ruta)
    if (len(im.shape) != 3 or min(im.shape) < 3 or max(im.shape) > 512
            or np.prod(im.shape) > 64_000_000 or not np.isfinite(im.affine).all()
            or abs(np.linalg.det(im.affine[:3, :3])) < .01
            or im.header.get_xyzt_units()[0] not in ("mm", "unknown")):
        raise ValueError("T1 no utilizable.")
    q, qc = im.get_qform(coded=True)
    s, sc = im.get_sform(coded=True)
    if not (qc or sc) or (qc and sc and not np.allclose(q, s, atol=.1, rtol=0)):
        raise ValueError("Orientación del T1 ambigua.")
    d = im.get_fdata(dtype=np.float32)
    if not np.isfinite(d).all() or np.ptp(d) <= 0:
        raise ValueError("Señal de T1 no utilizable.")
    return im, d


def _leer_mascara(archivo, ref):
    im = nib.load(archivo)
    if im.shape != ref.shape or not np.allclose(im.affine, ref.affine, rtol=0, atol=.001):
        raise ValueError("La máscara no conserva la geometría del T1.")
    valores = np.asarray(im.dataobj)
    if not np.all(np.isin(valores, [0, 1])) or not valores.any() or valores.all():
        raise ValueError("Máscara cerebral no utilizable.")
    return valores.astype(bool)


def _extraer(metodo, t1, ref, temp, modo, ejecucion):
    inicio = time.perf_counter()
    if metodo == "synthstrip":
        fs = _ruta("SUITE_FREESURFER", "~/opt/freesurfer-8.2.0-arm64")
        python = _ruta("SUITE_PY_SYNTHSTRIP", "~/miniconda/envs/fspython-arm64/bin/python")
        carpeta, dispositivo, reintento = _modelo(metodo, python, t1, temp, modo, 120, FREESURFER_HOME=str(fs))
        archivo = carpeta / "mascara.nii.gz"
    elif metodo == "hdbet":
        python = _ruta("SUITE_PY_HDBET", "~/miniconda/envs/hdbet/bin/python")
        carpeta, dispositivo, reintento = _modelo(metodo, python, t1, temp, modo, 180)
        archivo = carpeta / "mascara.nii.gz"
    elif metodo == "bet":
        fsl = _ruta("SUITE_FSL", os.environ.get("FSLDIR") or "~/fsl")
        dispositivo, reintento = "cpu", False
        archivo = temp / "bet_mask.nii.gz"
        _ejecutar([fsl / "bin/bet", t1, temp / "bet", "-R", "-f", ".35", "-m"],
                  temp, 90, FSLDIR=str(fsl), FSLOUTPUTTYPE="NIFTI_GZ")
    else:
        raise ValueError("Método de extracción desconocido.")
    mascara = _leer_mascara(archivo, ref)
    ejecucion[metodo] = _tiempo(inicio, dispositivo, reintento)
    return mascara


def _dice(a, b):
    return float(2 * np.count_nonzero(a & b) / (np.count_nonzero(a) + np.count_nonzero(b)))


def _etiquetas_corticales(im, ref, mascara):
    # El atlas DKT de FastSurfer codifica corteza izquierda con 1xxx y derecha
    # con 2xxx. La afín del MGZ con su conformación es la de escáner, no tkRAS.
    corteza = resample_from_to(im, (ref.shape, ref.affine), order=0)
    datos = np.asarray(corteza.dataobj)
    izq = (datos >= 1000) & (datos < 2000)
    der = (datos >= 2000) & (datos < 3000)
    if not izq.any() or not der.any() or not np.isfinite(datos).all():
        raise ValueError("Faltan las etiquetas de corteza bilateral.")
    # Un desacuerdo grande indica que las dos rejillas deben revisarse.
    cobertura = np.count_nonzero((izq | der) & mascara) / np.count_nonzero(izq | der)
    if cobertura < .75:
        raise ValueError("La corteza y la máscara no concuerdan en el espacio T1.")
    return np.where(izq | der, datos, 0).astype(np.uint16), float(cobertura)


def _corteza(t1, ref, mascara, temp, modo, ejecucion):
    inicio = time.perf_counter()
    raiz = _ruta("SUITE_FASTSURFER", "~/herramientas/FastSurfer-fs82")
    python = _ruta("SUITE_PY_FASTSURFER", "~/miniconda/envs/fastsurfer-fs82/bin/python")
    parametros = []
    for plano, codigo in (("axial", "ax"), ("coronal", "cor"), ("sagittal", "sag")):
        peso = raiz / "checkpoints" / f"aparc_vinn_{plano}_v2.0.0.pkl"
        if not peso.is_file() or not peso.stat().st_size:
            raise FileNotFoundError("Faltan pesos DKT locales.")
        parametros.extend(["--ckpt_" + codigo, peso])
    carpeta, dispositivo, reintento = _modelo("fastsurfer", python, t1, temp, modo, 720, *parametros, cwd=raiz)
    im = nib.load(carpeta / "modelo/mri/aparc.DKTatlas+aseg.deep.mgz")
    etiquetas = _etiquetas_corticales(im, ref, mascara)
    ejecucion["fastsurfer"] = _tiempo(inicio, dispositivo, reintento)
    return etiquetas

_ERRORES = (ValueError, OSError, RuntimeError, subprocess.SubprocessError, nib.filebasedimages.ImageFileError)


def preparar(t1, salida, metodo="auto", *, comparar=False, corteza=False, t1_original=None):
    modo = os.environ.get("SUITE_DISPOSITIVO", "auto")
    if modo not in ("auto", "cpu", "cuda"):
        raise ValueError("SUITE_DISPOSITIVO debe ser auto, cpu o cuda.")
    salida = Path(salida).absolute()
    salida.mkdir(parents=True, exist_ok=True)
    ref, datos = _leer_t1(t1)
    avisos = []
    metodos = ["synthstrip", "hdbet", "bet"] if metodo == "auto" else [metodo]
    if modo == "cuda" and metodo == "auto":
        metodos.remove("bet")
    if comparar:
        metodos += [m for m in ("synthstrip", "hdbet") if m not in metodos]
    mascaras = {}
    info = {"version": 1, "metodo": None, "superficie": "intensidad",
            "dice_synthstrip_hdbet": None, "avisos": avisos, "ejecucion": {},
            "fuente_tiempos": "Segundos de reloj monotónico por método, desde la preparación del subproceso "
            "hasta validar su salida, incluidos los reintentos. Dispositivo de la primera convolución de cada red."}
    with tempfile.TemporaryDirectory(prefix="anat-", dir=salida) as carpeta:
        temp = Path(carpeta)
        limpio = temp / "t1.nii.gz"
        _guardar(datos, ref, limpio)
        for m in metodos:
            if info["metodo"] and not (comparar and m in ("synthstrip", "hdbet")):
                continue
            try:
                mascaras[m] = _extraer(m, limpio, ref, temp, modo, info["ejecucion"])
                if not info["metodo"]:
                    info["metodo"] = m
            except _ERRORES:
                if m == metodo or (modo == "cuda" and comparar):
                    raise
                avisos.append({"synthstrip": "SynthStrip", "hdbet": "HD-BET", "bet": "BET"}[m]
                              + " no produjo una máscara utilizable en este equipo.")
        if not info["metodo"]:
            raise ValueError("No se pudo extraer el cerebro.")
        mascara = mascaras[info["metodo"]]
        if comparar and "synthstrip" in mascaras and "hdbet" in mascaras:
            info["dice_synthstrip_hdbet"] = _dice(mascaras["synthstrip"], mascaras["hdbet"])
            info["fuente_dice"] = ("2 × vóxeles de intersección entre SynthStrip y HD-BET / suma de los "
                                   "vóxeles de ambas máscaras del mismo T1. Mide concordancia, no exactitud.")
        _guardar(mascara.astype(np.uint8), ref, temp / "brain_mask.nii.gz")
        _guardar(np.where(mascara, datos, 0), ref, temp / "brain.nii.gz")
        nombres = ["brain.nii.gz", "brain_mask.nii.gz"]
        if corteza:
            try:
                if t1_original is not None:
                    original, fuente = _leer_t1(t1_original)
                    limpio = temp / "original.nii.gz"
                    _guardar(fuente, original, limpio)
                etiquetas, cobertura = _corteza(limpio, ref, mascara, temp, modo, info["ejecucion"])
                _guardar(etiquetas, ref, temp / "corteza.nii.gz")
                nombres.append("corteza.nii.gz")
                info.update(superficie="fastsurfer", cobertura_cortical=cobertura,
                            fuente_cobertura="Fracción de vóxeles corticales DKT dentro de la máscara cerebral.",
                            fuente_corteza="FastSurferCNN VINN, segmentación DKT con etiquetas corticales "
                            "de ambos hemisferios. Remuestreo por vecino más próximo al T1 de análisis.")
            except _ERRORES:
                if modo == "cuda":
                    raise
                info["ejecucion"].pop("fastsurfer", None)
                avisos.append("Sin segmentación cortical utilizable de FastSurfer. Se conserva la vista de intensidad T1.")
        (temp / "anatomia.json").write_text(json.dumps(info, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        for nombre in [*nombres, "anatomia.json"]:
            (temp / nombre).replace(salida / nombre)
    return info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--t1", type=Path, required=True)
    p.add_argument("--salida", type=Path, required=True)
    p.add_argument("--metodo", choices=["auto", "synthstrip", "hdbet", "bet"], default="auto")
    p.add_argument("--comparar", action="store_true", help="Calcula Dice entre SynthStrip y HD-BET")
    p.add_argument("--corteza", action="store_true", help="Reconstruye la superficie de las etiquetas corticales DKT")
    p.add_argument("--t1-original", type=Path, help="Mismo T1 antes del remuestreo a la rejilla de análisis")
    args = p.parse_args()
    try:
        info = preparar(**vars(args))
    except _ERRORES:
        print("No se pudo completar la extracción cerebral. Revisa el T1, los pesos y los entornos.", file=sys.stderr)
        return 1
    print(json.dumps(info, ensure_ascii=False, allow_nan=False))
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--inferir"]:
        _inferir(*sys.argv[2:])
    else:
        sys.exit(main())
