#!/usr/bin/env python
"""Pipeline de fMRI de tareas paral servidor de análisis (ARM, todo nativo).

Para un sujeto/sesión de un dataset BIDS:
  1. afni_proc.py en el espacio del propio paciente (sobre su T1), modelo REML (ARMA 1,1)
     + control de calidad HTML de AFNI.
  2. Reporte HTML de nilearn (matriz de diseño, contrastes, mapas, tabla de clústeres).
  3. Figuras con umbral transparente en convención radiológica (figuras.py).
  4. Visor NiiVue autocontenido con cortes manuales (visor.py).
  5. resumen.json con métricas de calidad y picos.

Uso:
  python fmri_tareas.py --bids DIR --sub 07 --ses test --task fingerfootlips --out DIR \
      [--nombres Finger=Dedos,Foot=Pie,Lips=Labios] [--hilos 5]
"""
import argparse, csv, glob, json, os, re, shutil, subprocess, sys
import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)


def sh(cmd, log=None, env=None):
    with open(log, "a") if log else open(os.devnull, "w") as f:
        r = subprocess.run(cmd, shell=True, stdout=f, stderr=subprocess.STDOUT, env=env,
                           executable="/bin/bash")
    if r.returncode:
        raise RuntimeError(f"falló ({r.returncode}): {cmd[:120]}… ver {log}")


def bids_archivo(bids, sub, ses, task, sufijo, modal):
    base = f"{bids}/sub-{sub}" + (f"/ses-{ses}" if ses else "")
    pat = f"{base}/{modal}/sub-{sub}" + (f"_ses-{ses}" if ses else "") + \
        (f"_task-{task}" if task and modal == "func" else "") + f"*{sufijo}"
    hits = sorted(glob.glob(pat))
    return hits[0] if hits else None


def heredado(bids, sub, ses, task, sufijo):
    """Busca un archivo BIDS por herencia: sesión → sujeto → raíz."""
    cands = []
    if ses:
        cands.append(f"{bids}/sub-{sub}/ses-{ses}/func/sub-{sub}_ses-{ses}_task-{task}{sufijo}")
    cands += [f"{bids}/sub-{sub}/func/sub-{sub}_task-{task}{sufijo}",
              f"{bids}/sub-{sub}/sub-{sub}_task-{task}{sufijo}", f"{bids}/task-{task}{sufijo}"]
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def etiqueta(s):
    return re.sub(r"[^A-Za-z0-9_]", "_", s)


def limpiar(res, subj):
    """Borra series 4D intermedias (~1.8 GB por estudio). Se conservan stats, anat, máscaras,
    matrices X, el control de calidad HTML, pb00/pb01 y errts REML (para ACF/clustsim)."""
    pats = ["bold_blur.nii.gz", f"errts.{subj}+orig.*", f"fitts.{subj}*", f"all_runs.{subj}*",
            f"pb02.{subj}.*", f"pb03.{subj}.*", f"pb04.{subj}.*"]
    for p in pats:
        for f in glob.glob(f"{res}/{p}"):
            os.remove(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bids", required=True); ap.add_argument("--sub", required=True)
    ap.add_argument("--ses", default=""); ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--nombres", default="", help="trial_type=Nombre,… (nombres en figuras)")
    ap.add_argument("--hilos", type=int, default=5)
    ap.add_argument("--blur", type=float, default=6.0)
    a = ap.parse_args()

    bids = os.path.abspath(os.path.expanduser(a.bids))
    sid = f"sub-{a.sub}" + (f"_ses-{a.ses}" if a.ses else "")
    O = os.path.abspath(os.path.join(a.out, sid)); os.makedirs(O, exist_ok=True)
    log = f"{O}/pipeline.log"; open(log, "w").close()
    env = dict(os.environ, OMP_NUM_THREADS=str(a.hilos),
               PATH=os.path.expanduser("~/abin") + ":" + os.path.dirname(sys.executable) + ":" + os.environ["PATH"])
    # (los scripts de AFNI usan "#!/usr/bin/env python": bajo systemd no hay python en el PATH)

    bold = bids_archivo(bids, a.sub, a.ses, a.task, "_bold.nii.gz", "func")
    t1 = bids_archivo(bids, a.sub, a.ses, None, "_T1w.nii.gz", "anat") or \
        bids_archivo(bids, a.sub, "", None, "_T1w.nii.gz", "anat")
    ev_f = heredado(bids, a.sub, a.ses, a.task, "_events.tsv")
    js_f = heredado(bids, a.sub, a.ses, a.task, "_bold.json")
    if not (bold and t1 and ev_f):
        sys.exit(f"faltan archivos: bold={bold} t1={t1} events={ev_f}")
    meta = json.load(open(js_f)) if js_f else {}
    TR = float(meta.get("RepetitionTime") or subprocess.check_output(
        f"3dinfo -tr {bold}", shell=True, env=env).decode().strip())

    nombres = dict(p.split("=", 1) for p in a.nombres.split(",") if "=" in p)
    eventos = list(csv.DictReader(open(ev_f), delimiter="\t"))
    tipos = list(dict.fromkeys(e["trial_type"] for e in eventos))
    conds = [dict(tipo=t, lab=etiqueta(nombres.get(t, t)).lower(), nombre=nombres.get(t, t)) for t in tipos]

    # volúmenes iniciales fuera de equilibrio (fracción de outliers > 0.1 al inicio, máx. 5)
    of = f"{O}/outcount_crudo.1D"
    sh(f"3dToutcount -automask -fraction -polort 3 -legendre {bold} > {of}", log, env)
    oc = np.loadtxt(of)
    nquitar = 0
    while nquitar < 5 and oc[nquitar] > 0.1:
        nquitar += 1

    stim = f"{O}/stim"; os.makedirs(stim, exist_ok=True)
    for c in conds:
        ons = [e["onset"] for e in eventos if e["trial_type"] == c["tipo"]]
        durs = sorted({float(e["duration"]) for e in eventos if e["trial_type"] == c["tipo"]})
        c["dur"] = durs[0] if len(durs) == 1 else None
        if c["dur"] is None:   # duraciones variables → married timing
            ons = [f'{e["onset"]}:{e["duration"]}' for e in eventos if e["trial_type"] == c["tipo"]]
        open(f"{stim}/{c['lab']}.1D", "w").write(" ".join(ons) + "\n")
    tpat = ""
    if meta.get("SliceTiming"):
        open(f"{stim}/slice_times.1D", "w").write(" ".join(f"{t:.6f}" for t in meta["SliceTiming"]) + "\n")
        tpat = f"-tshift_opts_ts -tpattern @{stim}/slice_times.1D"

    stim_args = " ".join(f"{stim}/{c['lab']}.1D" for c in conds)
    labels = " ".join(c["lab"] for c in conds)
    basis = " ".join(f"'BLOCK({c['dur']:g},1)'" if c["dur"] else "'dmBLOCK(1)'" for c in conds)
    stim_types = " ".join("times" if c["dur"] else "AM1" for c in conds)
    glts, k = [], 1
    if len(conds) > 1:
        for c in conds:
            otros = [o for o in conds if o is not c]
            w = 1.0 / len(otros)
            expr = f"{c['lab']} " + " ".join(f"-{w:.4g}*{o['lab']}" for o in otros)
            glts.append(f"-gltsym 'SYM: {expr}' -glt_label {k} {c['lab']}_vs_resto"); k += 1
    res = f"{O}/afni"
    if os.path.isdir(res):
        shutil.rmtree(res)
    script = f"""#!/bin/tcsh
cd {O}
afni_proc.py -subj_id {etiqueta(sid)} -script proc.afni -scr_overwrite -out_dir afni \\
  -blocks tshift align volreg blur mask scale regress \\
  -copy_anat {t1} -anat_has_skull yes -dsets {bold} \\
  -tcat_remove_first_trs {nquitar} {tpat} \\
  -align_unifize_epi local -align_opts_aea -cost lpc+ZZ -giant_move -check_flip \\
  -volreg_align_to MIN_OUTLIER -volreg_align_e2a -volreg_warp_dxyz 2 -volreg_compute_tsnr yes \\
  -blur_size {a.blur:g} -mask_epi_anat yes \\
  -regress_stim_times {stim_args} -regress_stim_labels {labels} \\
  -regress_basis_multi {basis} -regress_stim_types {stim_types} \\
  -regress_stim_times_offset {-nquitar * TR:g} \\
  -regress_motion_per_run -regress_censor_motion 0.3 -regress_censor_outliers 0.05 \\
  -regress_opts_3dD -jobs {a.hilos} {' '.join(glts)} \\
  -regress_reml_exec -regress_compute_fitts -regress_make_ideal_sum sum_ideal.1D \\
  -regress_est_blur_epits -regress_est_blur_errts -regress_run_clustsim no \\
  -html_review_style pythonic -execute
"""
    open(f"{O}/afni_proc.tcsh", "w").write(script)
    sh(f"tcsh {O}/afni_proc.tcsh", log, env)
    subj = etiqueta(sid)
    stats_h = glob.glob(f"{res}/stats.{subj}_REML+orig.HEAD")
    if not stats_h:
        raise RuntimeError(f"afni_proc no produjo stats REML; ver {log}")

    # NIfTI para nilearn/figuras/visor
    for src, dst in [(f"stats.{subj}_REML+orig", "stats.nii.gz"), (f"anat_final.{subj}+orig", "anat.nii.gz"),
                     (f"full_mask.{subj}+orig", "mascara.nii.gz"), (f"pb03.{subj}.r01.blur+orig", "bold_blur.nii.gz")]:
        sh(f"3dAFNItoNIFTI -overwrite -prefix {res}/{dst} {res}/{src}", log, env)

    # métricas de calidad de AFNI
    rev = {}
    for line in open(f"{res}/out.ss_review.{subj}.txt"):
        if ":" in line:
            kk, vv = line.split(":", 1); rev[kk.strip()] = vv.strip()
    df = int(float(rev["degrees of freedom left"]))
    labs = subprocess.check_output(f"3dinfo -label {res}/stats.nii.gz", shell=True, env=env).decode().strip().split("|")

    # contrastes que se dibujan: "vs resto" si hay más de una condición
    dib = []
    for c in conds:
        nom = f"{c['lab']}_vs_resto" if len(conds) > 1 else c["lab"]
        dib.append(dict(nombre=c["nombre"], it=labs.index(f"{nom}#0_Tstat"), ib=labs.index(f"{nom}#0_Coef")))

    # 2) nilearn
    import reporte_nilearn
    reporte_nilearn.correr(res, subj, eventos, conds, TR, nquitar, f"{O}/reporte_nilearn.html", sid)
    # 3) figuras
    import figuras
    picos = figuras.render(res, f"{O}/figuras", dib, df, titulo=sid)
    # 4) visor
    import visor
    visor.crear(res, f"{O}/visor.html", dib, df, titulo=f"{sid} · {a.task}", picos=picos["picos"])

    num = lambda k: float(rev[k].split()[0]) if k in rev else None
    resumen = dict(
        estudio=sid, tarea=a.task, TR=TR, volumenes_quitados_inicio=nquitar,
        volumenes=int(num("TRs total (uncensored)")), volumenes_censurados=int(num("TRs censored")),
        fraccion_censurada=num("censor fraction"), movimiento_medio_mm=num("average motion (per TR)"),
        desplazamiento_max_mm=num("max motion displacement"), tsnr=num("TSNR average"),
        dice_epi_t1=num("anat/EPI mask Dice coef"), gl=df, picos=picos,
        archivos=dict(qc_afni="afni/QC_" + subj + "/index.html", nilearn="reporte_nilearn.html",
                      visor="visor.html", figuras=sorted(os.listdir(f"{O}/figuras"))))
    json.dump(resumen, open(f"{O}/resumen.json", "w"), indent=2, ensure_ascii=False)
    limpiar(res, subj)
    print("OK", sid)


if __name__ == "__main__":
    main()
