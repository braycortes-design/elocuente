#!/usr/bin/env python
"""Pipeline de fMRI de tareas (Linux ARM64 o x86-64, todo nativo).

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
import argparse, glob, json, os, re, shutil, subprocess, sys
import numpy as np
import nibabel as nib

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import diseno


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
    if task:
        hits = [h for h in hits if f"_task-{task}_" in os.path.basename(h)]
        if len(hits) > 1:
            raise ValueError("Hay varios BOLD de la misma tarea. Separar corridas o ecos antes del ajuste.")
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


def calidad_modelo(res, subj, conds, rev):
    """Lo que piden ACR, Dictado ASFNR y COBIDAS sobre movimiento: censura, grados de libertad, correlación del
    movimiento con la tarea, orientación (check_flip) y valores topados en 4095. Umbrales del semáforo: criterio
    del centro (ninguna guía fija números)."""
    def leer(f):
        try:
            return np.atleast_2d(np.loadtxt(f).T).T if os.path.exists(f) else None
        except ValueError:
            return None
    enorm = leer(f"{res}/motion_{subj}_enorm.1D")
    dfile = leer(f"{res}/dfile_rall.1D")
    cens = leer(f"{res}/censor_{subj}_combined_2.1D")
    r_enorm, r_param = None, None
    ideales = [leer(f"{res}/ideal_{c['lab']}.1D") for c in conds]
    ideales = [i[:, 0] for i in ideales if i is not None]
    if ideales and enorm is not None:
        ok = np.ones(len(ideales[0]), bool)
        if cens is not None and len(cens) == len(ok):
            ok = cens[:, 0] > 0
        def r(a, b):
            a, b = a[ok], b[ok]
            return float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 0.0
        r_enorm = max((abs(r(i, enorm[:, 0])) for i in ideales), default=None)
        if dfile is not None and dfile.shape[1] >= 6:
            r_param = max(abs(r(i, dfile[:, k])) for i in ideales for k in range(6))
    fr = diseno.numero_afni(rev, "censor fraction")
    gl = int(diseno.numero_afni(rev, "degrees of freedom left"))
    flip = rev.get("flip guess", "").strip() or None
    topes = None
    w = f"{res}/out.4095_warn.txt"
    if os.path.exists(w):
        topes = open(w).read().strip() or None
    rojo = fr > 0.3 or gl < 40 or (r_param or 0) > 0.5 or (flip not in (None, "NO_FLIP"))
    ambar = fr > 0.2 or gl < 60 or (r_param or 0) > 0.3 or bool(topes)
    motivos = []
    if fr > 0.2:
        motivos.append(f"{fr:.0%} de volúmenes censurados")
    if gl < 60:
        motivos.append(f"{gl} grados de libertad")
    if (r_param or 0) > 0.3:
        motivos.append(f"el movimiento sigue a la tarea (r = {r_param:.2f})")
    if flip not in (None, "NO_FLIP"):
        motivos.append(f"check_flip sugiere izquierda y derecha invertidas ({flip})")
    if topes:
        motivos.append("valores topados en 4095")
    return {"r_mov_tarea": None if r_param is None else round(r_param, 3),
            "r_desplazamiento_tarea": None if r_enorm is None else round(r_enorm, 3),
            "flip": flip, "aviso_4095": topes,
            "semaforo": "rojo" if rojo else "ambar" if ambar else "verde", "motivos_calidad": motivos}


def revision_afni(res, subj):
    rev = {}
    with open(f"{res}/out.ss_review.{subj}.txt") as archivo:
        for line in archivo:
            if ":" in line:
                k, v = line.split(":", 1)
                rev[k.strip()] = v.strip()
    return rev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bids", required=True); ap.add_argument("--sub", required=True)
    ap.add_argument("--ses", default=""); ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--nombres", default="", help="trial_type=Nombre,… (nombres en figuras)")
    ap.add_argument("--hilos", type=int, default=5)
    ap.add_argument("--blur", type=float, default=6.0)
    ap.add_argument("--blip_inverso", help="dinámicas con la codificación de fase invertida (topup de AFNI: bloque blip)")
    ap.add_argument("--retroicor", help="regresores fisiológicos por volumen (retroicor.py), uno por fila")
    a = ap.parse_args()

    bids = os.path.abspath(os.path.expanduser(a.bids))
    sid = f"sub-{a.sub}" + (f"_ses-{a.ses}" if a.ses else "")
    O = os.path.abspath(os.path.join(a.out, sid)); os.makedirs(O, exist_ok=True)
    log = f"{O}/pipeline.log"; open(log, "w").close()
    # AFNI_LEFT_IS_LEFT=NO: las imágenes del control de calidad de AFNI en convención radiológica, como el reporte,
    # aunque el ~/.afnirc de la máquina diga otra cosa.
    env = dict(os.environ, OMP_NUM_THREADS=str(a.hilos), AFNI_LEFT_IS_LEFT="NO", AFNI_ENVIRON_WARNINGS="NO",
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
    img = nib.load(bold)
    TR = diseno.tr_segundos(img, meta)
    tiempos = diseno.cortes_afni(img, meta, TR)
    nombres = dict(p.split("=", 1) for p in a.nombres.split(",") if "=" in p)
    eventos = diseno.leer_eventos(ev_f, TR * img.shape[3])
    conds = diseno.condiciones(eventos, nombres)
    plan = diseno.contrastes(conds)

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
    # Tiempo de corte: sólo con el orden real. Philips no lo guarda en el DICOM; sin él, 3dTshift sólo copiaría la
    # serie, así que se quita el bloque y el resumen lo declara (COBIDAS pide reportarlo).
    tpat, bloques = "", "align volreg blur mask scale regress"
    st = {"corregido": False, "fuente": None,
          "motivo": "el DICOM no trae el orden de cortes y el caso no lo declara"}
    if tiempos:
        open(f"{stim}/slice_times.1D", "w").write(" ".join(f"{t:.6f}" for t in tiempos) + "\n")
        tpat = f"-tshift_opts_ts -tpattern @{stim}/slice_times.1D"
        bloques = "tshift " + bloques
        st = {"corregido": True, "fuente": meta.get("SliceTimingFuente") or "JSON BIDS", "motivo": None}

    # Distorsión: con dinámicas de fase invertida, afni_proc estima el campo con 3dQwarp -plusminus (bloque blip),
    # que la OHBM pide siempre que se pueda. Va después de tshift y antes de align.
    blip, dist = "", {"corregida": False, "motivo": "el protocolo no trae dinámicas con la fase invertida"}
    if a.blip_inverso:
        bloques = bloques.replace("align", "blip align", 1)
        blip = f"-blip_reverse_dset {a.blip_inverso} "
        dist = {"corregida": True, "metodo": "AFNI blip (3dQwarp -plusminus) con dinámicas de fase invertida", "motivo": None}

    # RETROICOR por volumen como regresores de ruido; se recortan los volúmenes quitados al inicio.
    fisio = ""
    if a.retroicor:
        R_ = np.loadtxt(a.retroicor, ndmin=2)
        if len(R_) != img.shape[3] or not np.isfinite(R_).all():
            raise ValueError("RETROICOR requiere una fila finita por volumen almacenado.")
        R_ = R_[nquitar:]
        np.savetxt(f"{stim}/retroicor.1D", R_ - R_.mean(0), fmt="%.6f")
        fisio = f"-regress_extra_ortvec {stim}/retroicor.1D -regress_extra_ortvec_labels retroicor "

    stim_args = " ".join(f"{stim}/{c['lab']}.1D" for c in conds)
    labels = " ".join(c["lab"] for c in conds)
    basis = " ".join(f"'BLOCK({c['dur']:g},1)'" if c["dur"] else "'dmBLOCK(1)'" for c in conds)
    stim_types = " ".join("times" if c["dur"] else "AM1" for c in conds)
    glts = []
    for contraste in plan:
        if len(contraste["pesos"]) > 1:
            expr = " ".join(f"{w:+.12g}*{lab}" for lab, w in contraste["pesos"].items())
            clave = contraste["subbrick"].split("#")[0]
            glts.append(f"-gltsym 'SYM: {expr}' -glt_label {len(glts) + 1} {clave}")
    res = f"{O}/afni"
    if os.path.isdir(res):
        shutil.rmtree(res)
    script = f"""#!/bin/tcsh
cd {O}
afni_proc.py -subj_id {etiqueta(sid)} -script proc.afni -scr_overwrite -out_dir afni \\
  -blocks {bloques} \\
  -copy_anat {t1} -anat_has_skull yes -dsets {bold} \\
  -tcat_remove_first_trs {nquitar} {tpat} {blip}\\
  -align_unifize_epi local -align_opts_aea -cost lpc+ZZ -giant_move -check_flip \\
  -volreg_align_to MIN_OUTLIER -volreg_align_e2a -volreg_warp_dxyz 2 -volreg_compute_tsnr yes \\
  -blur_size {a.blur:g} -mask_epi_anat yes \\
  -regress_stim_times {stim_args} -regress_stim_labels {labels} \\
  -regress_basis_multi {basis} -regress_stim_types {stim_types} \\
  -regress_stim_times_offset {-nquitar * TR:g} \\
  -regress_motion_per_run -regress_censor_motion 0.3 -regress_censor_outliers 0.05 {fisio}\\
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
                     (f"full_mask.{subj}+orig", "mascara.nii.gz"),
                     (os.path.basename(glob.glob(f"{res}/pb0*.{subj}.r01.blur+orig.HEAD")[0])[:-5], "bold_blur.nii.gz")]:
        sh(f"3dAFNItoNIFTI -overwrite -prefix {res}/{dst} {res}/{src}", log, env)

    # métricas de calidad de AFNI
    rev = revision_afni(res, subj)
    df = int(diseno.numero_afni(rev, "degrees of freedom left"))
    labs = subprocess.check_output(f"3dinfo -label {res}/stats.nii.gz", shell=True, env=env).decode().strip().split("|")

    dib = [dict(nombre=c["nombre"], it=labs.index(c["subbrick"]),
                ib=labs.index(c["subbrick"].replace("_Tstat", "_Coef"))) for c in plan]

    # 2) nilearn
    import reporte_nilearn
    reporte_nilearn.correr(res, subj, eventos, conds, TR, nquitar, f"{O}/reporte_nilearn.html", sid)
    # 3) figuras
    import figuras
    picos = figuras.render(res, f"{O}/figuras", dib, df, titulo=sid)
    # 4) visor
    import visor
    visor.crear(res, f"{O}/visor.html", dib, df, titulo=f"{sid} · {a.task}", picos=picos["picos"])

    guardar_resumen(O, sid, a, conds, TR, nquitar, picos, st, dist, rev)
    limpiar(res, subj)
    print("OK", sid)


def guardar_resumen(O, sid, a, conds, TR, nquitar, picos, st, dist, rev):
    """Genera el resumen a partir de una corrida ya ajustada y de su revisión AFNI."""
    res, subj = f"{O}/afni", etiqueta(sid)
    def num(k):
        return diseno.numero_afni(rev, k)
    df = int(num("degrees of freedom left"))
    plan = diseno.contrastes(conds)
    calidad = calidad_modelo(res, subj, conds, rev)
    resumen = dict(
        estudio=sid, tarea=a.task, TR=TR, contrastes=plan, blur_mm=a.blur, afni=rev.get("AFNI version"), volumenes_quitados_inicio=nquitar,
        volumenes=int(num("TRs total (uncensored)")), volumenes_censurados=int(num("TRs censored")),
        fraccion_censurada=num("censor fraction"), movimiento_medio_mm=num("average motion (per TR)"),
        desplazamiento_max_mm=num("max motion displacement"), tsnr=num("TSNR average"),
        dice_epi_t1=num("anat/EPI mask Dice coef"), gl=df, picos=picos, slice_timing=st, distorsion=dist, retroicor=bool(a.retroicor), **calidad,
        archivos=dict(qc_afni="afni/QC_" + subj + "/index.html", nilearn="reporte_nilearn.html",
                      visor="visor.html", figuras=sorted(os.listdir(f"{O}/figuras"))))
    with open(f"{O}/resumen.json.tmp", "w") as f:
        json.dump(resumen, f, indent=2, ensure_ascii=False, allow_nan=False)
    os.replace(f"{O}/resumen.json.tmp", f"{O}/resumen.json")


if __name__ == "__main__":
    main()
