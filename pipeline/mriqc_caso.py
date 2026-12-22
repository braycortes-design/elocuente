#!/usr/bin/env python3
"""MRIQC sobre el BIDS de un caso, con el entorno que funciona en la Spark (ARM).

MRIQC 24.0.2 vive en ~/venvs/mriqc. En ARM necesita tres cosas que no trae solo:
  - ANTs 2.5 o más nuevo (compilado en ~/opt/ants-2.6.5; el 2.3.5 de HippUnfold falla en antsAffineInitializer);
  - FREESURFER_HOME con el modelo de SynthStrip y un build-stamp que nipype sepa leer (~/opt/mriqc_fs);
  - AFNI en el PATH.

Escribe en <caso>/mriqc los reportes HTML de MRIQC y mriqc_resumen.json con las métricas clave por corrida
(tSNR de MRIQC, FD medio, porcentaje sobre su umbral de FD, DVARS, AOR, AQI, GSR, FWHM).
Si el caso ya tiene reporte, actualiza su bloque MRIQC sin repetir el análisis de mapas.

Uso: python mriqc_caso.py <carpeta del caso> [--nprocs 16]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

if __package__:
    from .mriqc_reporte import preparar_mriqc, actualizar_mriqc_reporte
else:
    from mriqc_reporte import preparar_mriqc, actualizar_mriqc_reporte

H = os.path.expanduser("~")
MRIQC = f"{H}/venvs/mriqc/bin/mriqc"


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
    r = subprocess.run([MRIQC, bids, sal, "participant", "-m", "bold", "--no-sub", "--notrack", "--nprocs", str(a.nprocs),
                        "--omp-nthreads", str(max(1, a.nprocs // 2)), "-w", trabajo], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode:
        sys.exit("MRIQC falló:\n" + r.stderr[-2000:])
    shutil.rmtree(trabajo, ignore_errors=True)
    res = preparar_mriqc(sal)
    # Conservar los campos que consumían los lectores del resumen anterior.
    res["version"] = res["versiones"][0] if len(res["versiones"]) == 1 else None
    res["etiquetas"] = {d["clave"]: d["nombre"] for d in res["definiciones"]}
    for corrida in res["corridas"]:
        corrida.update({m["clave"]: m["valor"] for m in corrida["metricas"] if m["valor"] is not None})
    resumen = os.path.join(sal, "mriqc_resumen.json")
    if os.path.isfile(resumen):
        from datetime import datetime
        shutil.copy2(resumen, resumen + ".bak_mriqc_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    with open(resumen, "w", encoding="utf-8") as archivo:
        json.dump(res, archivo, ensure_ascii=False, indent=2, allow_nan=False)
    actualizar_mriqc_reporte(a.caso)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
