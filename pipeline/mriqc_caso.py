#!/usr/bin/env python3
"""MRIQC sobre el BIDS de un caso, con el entorno que funciona en la Spark (ARM).

MRIQC 24.0.2 vive en ~/venvs/mriqc. En ARM necesita tres cosas que no trae solo:
  - ANTs 2.5 o más nuevo (compilado en ~/opt/ants-2.6.5; el 2.3.5 de HippUnfold falla en antsAffineInitializer);
  - FREESURFER_HOME con el modelo de SynthStrip y un build-stamp que nipype sepa leer (~/opt/mriqc_fs);
  - AFNI en el PATH.

Escribe en <caso>/mriqc los reportes HTML de MRIQC y mriqc_resumen.json con las métricas clave por corrida
(tSNR crudo, FD medio, % de volúmenes con FD > 0.2 mm, DVARS, AOR, AQI, GSR, FWHM). Tarda unos 2 min por corrida.

Uso: python mriqc_caso.py <carpeta del caso> [--nprocs 16]
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

H = os.path.expanduser("~")
MRIQC = f"{H}/venvs/mriqc/bin/mriqc"
CLAVES = {"tsnr": "tSNR crudo", "fd_mean": "FD medio (mm)", "fd_perc": "% FD > 0.2 mm", "dvars_std": "DVARS estandarizado",
          "aor": "fracción de atípicos (AOR)", "aqi": "índice de calidad (AQI)", "gsr_y": "fantasma (GSR y)",
          "fwhm_avg": "suavidad intrínseca FWHM (vóx)"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("caso"); ap.add_argument("--nprocs", type=int, default=16)
    a = ap.parse_args()
    bids = os.path.join(a.caso, "bids")
    if not os.path.isdir(bids):
        sys.exit(f"no existe {bids}: corre antes la suite")
    sal, trabajo = os.path.join(a.caso, "mriqc"), os.path.join(a.caso, "mriqc_trabajo")
    env = dict(os.environ, FREESURFER_HOME=f"{H}/opt/mriqc_fs",
               PATH=f"{H}/venvs/mriqc/bin:{H}/opt/ants-2.6.5/bin:{H}/abin:" + os.environ["PATH"])
    r = subprocess.run([MRIQC, bids, sal, "participant", "-m", "bold", "--no-sub", "--nprocs", str(a.nprocs),
                        "--omp-nthreads", str(max(1, a.nprocs // 2)), "-w", trabajo], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode:
        sys.exit("MRIQC falló:\n" + r.stderr[-2000:])
    shutil.rmtree(trabajo, ignore_errors=True)
    corridas = []
    for js in sorted(glob.glob(os.path.join(sal, "sub-*", "func", "*_bold.json"))):
        d = json.load(open(js))
        nombre = os.path.basename(js).replace("_bold.json", "")
        html = nombre + "_bold.html"
        corridas.append({"corrida": nombre, "html": html if os.path.exists(os.path.join(sal, html)) else None,
                         **{k: round(float(d[k]), 3) for k in CLAVES if isinstance(d.get(k), (int, float))}})
    res = {"version": "MRIQC 24.0.2", "etiquetas": CLAVES, "corridas": corridas}
    json.dump(res, open(os.path.join(sal, "mriqc_resumen.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
