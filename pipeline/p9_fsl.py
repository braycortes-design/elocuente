#!/usr/bin/env python3
"""Segunda vía del análisis de tareas: FSL FEAT sobre el mismo BOLD, para ver en qué coincide con AFNI.

AFNI sigue siendo el mapa oficial (el que va a DICOM, al bisturí y a la lateralidad del reporte). FEAT repite el
análisis con otro software y aquí se comparan los dos. No se borra lo que ve uno solo: quedarse con la coincidencia
quitaría posible función junto a la lesión. Tampoco se ponderan los programas, porque no hay con qué justificar un peso.

  1. FEAT por corrida: mismos volúmenes iniciales descartados, mismo suavizado y mismos volúmenes censurados que
     AFNI (un regresor por volumen), tiempo de corte si se conoce (si no, derivada temporal), MCFLIRT, 6 parámetros
     de movimiento, doble gamma, FILM y registro BBR al T1. Los contrastes salen del mismo plan (tareas/diseno.py).
  2. Control del registro: cuántos milímetros separan el EPI de un programa y del otro ya puestos en el T1. Si pasan
     de DESFASE_MAX, la corrida se marca como no comparable y no se dibuja el acuerdo.
  3. Los dos mapas a p < 0.001 bilateral sin corregir, mismo recorte al parénquima y clúster mínimo de 160 mm³.
     Acuerdo por vóxel: 1 sólo AFNI, 2 sólo FSL, 3 ambos.
  4. Clústeres que ve un solo programa y no tocan al otro, con su distancia a la lesión.
  5. En lenguaje, lateralidad de cada programa y del promedio simple de las z.

Que los dos coincidan habla del procesamiento, no de la función: parten de los mismos datos y del mismo T1.

Uso: python p9_fsl.py ENTRADA.json SALIDA      (ENTRADA la escribe suite.py)
Salida: SALIDA/acuerdo_<lab>.nii.gz, z_<lab>_par.nii.gz y segunda_via.json
"""
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import nibabel as nib
import numpy as np
from scipy import stats
from scipy.ndimage import distance_transform_edt, label

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(os.path.dirname(AQUI), "tareas"))
import diseno  # noqa: E402
from enmascarar import a_rejilla  # noqa: E402
from p2_lateralidad import etiqueta, fila, li_bootstrap  # noqa: E402

FSL = os.environ.get("FSLDIR", os.path.expanduser("~/fsl"))
AFNI = os.environ.get("SUITE_AFNI", os.path.expanduser("~/abin"))
ENV = dict(os.environ, FSLDIR=FSL, FSLOUTPUTTYPE="NIFTI_GZ", AFNI_ENVIRON_WARNINGS="NO",
           PATH=f"{FSL}/share/fsl/bin:{FSL}/bin:{AFNI}:" + os.environ["PATH"])
Z_UMBRAL = float(stats.norm.isf(0.0005))   # p < 0.001 bilateral, como el mapa oficial
MIN_MM3 = 160
CERCA_MM = 10          # lo que se cuenta como «junto a la lesión» en el resumen
DESFASE_MAX = 4.0      # mm entre los dos registros; criterio operativo (alrededor de un vóxel de EPI), no clínico


def sh(cmd, log):
    with open(log, "a") as f:
        f.write(f"\n$ {cmd}\n"); f.flush()
        r = subprocess.run(cmd, shell=True, env=ENV, stdout=f, stderr=subprocess.STDOUT)
    if r.returncode:
        raise RuntimeError(f"falló: {cmd[:120]} (ver {log})")


# ---------------------------------------------------------------- FEAT
def tiempos_fsl(tiempos, tr):
    """Tiempos por corte en segundos -> fracción del TR que pide slicetimer --tcustom, con el centro del TR como
    referencia (la misma que usan sus opciones --odd y ascendente). El signo está comprobado en pruebas/test_fsl.py."""
    return [0.5 - t / tr for t in tiempos]


def confusores(censura, retroicor, ndelete, n):
    """Un regresor por volumen censurado en AFNI, más RETROICOR si lo hay. Devuelve None si no hay ninguno."""
    c = np.loadtxt(censura, ndmin=1).ravel()
    if len(c) != n:
        raise ValueError(f"La censura de AFNI tiene {len(c)} volúmenes y FEAT analiza {n}.")
    fuera = np.flatnonzero(c == 0)
    X = np.zeros((n, len(fuera)))
    X[fuera, np.arange(len(fuera))] = 1
    if retroicor:
        R = np.loadtxt(retroicor, ndmin=2)[ndelete:]
        if len(R) != n:
            raise ValueError("RETROICOR y FEAT no tienen los mismos volúmenes.")
        X = np.column_stack([X, R - R.mean(0)])
    return X if X.shape[1] else None


def pasa_altas(eventos, conds):
    """1.5 veces el ciclo más largo de las condiciones, y nunca menos de 90 s."""
    ciclos = []
    for c in conds:
        o = sorted(float(e["onset"]) for e in eventos if e["trial_type"] == c["tipo"])
        if len(o) > 1:
            ciclos.append(float(np.median(np.diff(o))))
    return round(max(90.0, 1.5 * max(ciclos)) if ciclos else 100.0)


def escribir_fsf(c, W, t1, nvol):
    """Diseño de FEAT para una corrida. Devuelve la ruta del .fsf."""
    tr, nd = c["tr"], c["ndelete"]
    eventos = diseno.leer_eventos(c["events"], nvol * tr)
    conds = c["condiciones"]
    derivada = not c.get("tiempos")
    ne, paso = len(conds), 2 if derivada else 1
    nr, nc = ne * paso, len(c["mapas"])
    st, st_file = 0, ""
    if c.get("tiempos"):
        st, st_file = 4, f"{W}/cortes.txt"
        np.savetxt(st_file, tiempos_fsl(c["tiempos"], tr), fmt="%.6f")
    conf = confusores(c["censura"], c.get("retroicor"), nd, nvol - nd)
    if conf is not None:
        np.savetxt(f"{W}/confusores.txt", conf, fmt="%.6f")
    L = [f"set fmri({k}) {v}" for k, v in dict(
        version="6.00", inmelodic=0, level=1, analysis=7, relative_yn=0, help_yn=0, featwatcher_yn=0, sscleanup_yn=0,
        outputdir=f'"{W}/corrida"', tr=f"{tr:.6f}", npts=nvol, ndelete=nd, tagfirst=1, multiple=1, inputtype=2,
        filtering_yn=1, brain_thresh=10, critical_z=5.3, noise=0.66, noisear=0.34, mc=1, sh_yn=0, regunwarp_yn=0,
        dwell=0.7, te=35, signallossthresh=10, unwarp_dir="y-", st=st, st_file=f'"{st_file}"', bet_yn=1,
        smooth=f"{c['blur']:g}", norm_yn=0, perfsub_yn=0, temphp_yn=1, templp_yn=0, melodic_yn=0, stats_yn=1,
        prewhiten_yn=1, motionevs=1, motionevsbeta='""', scriptevsbeta='""', robust_yn=0, mixed_yn=2,
        randomisePermutations=5000, evs_orig=ne, evs_real=nr, evs_vox=0, ncon_orig=nc, ncon_real=nc,
        nftests_orig=0, nftests_real=0, constcol=0, poststats_yn=1, threshmask='""', thresh=0, prob_thresh=0.05,
        z_thresh=3.29, zdisplay=0, zmin=2, zmax=8, rendertype=1, bgimage=1, tsplot_yn=0, reginitial_highres_yn=0,
        reginitial_highres_search=90, reginitial_highres_dof=3, reghighres_yn=1, reghighres_search=90,
        reghighres_dof="BBR", regstandard_yn=0, alternateReference_yn=0,
        regstandard=f'"{FSL}/data/standard/MNI152_T1_2mm_brain"', regstandard_search=90, regstandard_dof=12,
        regstandard_nonlinear_yn=0, regstandard_nonlinear_warpres=10, paradigm_hp=pasa_altas(eventos, conds),
        totalVoxels=0, ncopeinputs=0, confoundevs=int(conf is not None), con_mode_old="orig", con_mode="orig",
        conmask_zerothresh_yn=0, alternative_mask='""', init_initial_highres='""', init_highres='""',
        init_standard='""', overwrite_yn=1).items()]
    L += [f'set feat_files(1) "{c["bold"]}"', f'set highres_files(1) "{t1}"']
    if conf is not None:
        L.append(f'set confoundev_files(1) "{W}/confusores.txt"')
    for k, cond in enumerate(conds, 1):
        ev = f"{W}/ev_{cond['lab']}.txt"
        with open(ev, "w") as h:   # FEAT cuenta el tiempo desde el primer volumen que conserva
            for e in eventos:
                if e["trial_type"] == cond["tipo"]:
                    h.write(f"{float(e['onset']) - nd * tr:g} {float(e['duration']):g} 1\n")
        L += [f'set fmri(evtitle{k}) "{cond["lab"]}"', f"set fmri(shape{k}) 3", f"set fmri(convolve{k}) 3",
              f"set fmri(convolve_phase{k}) 0", f"set fmri(tempfilt_yn{k}) 1", f"set fmri(deriv_yn{k}) {int(derivada)}",
              f'set fmri(custom{k}) "{ev}"']
        L += [f"set fmri(ortho{k}.{j}) 0" for j in range(ne + 1)]
    for k, mp in enumerate(c["mapas"], 1):
        w = [float(mp["pesos"].get(cond["lab"], 0)) for cond in conds]
        for modo in ("real", "orig"):
            L += [f"set fmri(conpic_{modo}.{k}) 1", f'set fmri(conname_{modo}.{k}) "{mp["lab"]}"']
        L += [f"set fmri(con_orig{k}.{j}) {x:.6g}" for j, x in enumerate(w, 1)]
        reales = [y for x in w for y in ([x, 0.0] if derivada else [x])]
        L += [f"set fmri(con_real{k}.{j}) {x:.6g}" for j, x in enumerate(reales, 1)]
        L += [f"set fmri(conmask{k}_{j}) 0" for j in range(1, nc + 1) if j != k]
    ruta = f"{W}/diseno.fsf"
    with open(ruta, "w") as f:
        f.write("\n".join(L) + "\n")
    return ruta


def correr_feat(c, anat, blanca=None):
    """FEAT de una corrida en su carpeta de caché. listo.json se escribe al final: sin él, la corrida se repite."""
    W = c["cache"]
    F = f"{W}/corrida.feat"
    if os.path.exists(f"{W}/listo.json"):
        return True
    shutil.rmtree(W, ignore_errors=True); os.makedirs(W)
    log = f"{W}/feat.log"
    # FEAT busca el T1 completo quitando «_brain» del nombre; los dos son el T1 sin cráneo de AFNI.
    for n in ("t1", "t1_brain"):
        shutil.copyfile(anat, f"{W}/{n}.nii.gz")
    if blanca and os.path.exists(blanca):   # la misma segmentación que haría epi_reg para el BBR; FAST tarda minutos
        sh(f"fslmaths '{blanca}' -thr 0.5 -bin '{W}/t1_brain_wmseg'", log)
    nvol = int(nib.load(c["bold"]).shape[3])
    sh(f"feat '{escribir_fsf(c, W, f'{W}/t1_brain', nvol)}'", log)
    mat = f"{F}/reg/example_func2highres.mat"
    faltan = [x for x in [mat, f"{F}/mask.nii.gz", f"{F}/mean_func.nii.gz"]
              + [f"{F}/stats/zstat{k}.nii.gz" for k in range(1, len(c["mapas"]) + 1)] if not os.path.exists(x)]
    if faltan:   # feat termina con código 0 aunque falle por dentro
        raise RuntimeError(f"FEAT no terminó en {c['serie']}: falta {os.path.basename(faltan[0])} (ver {log})")
    xfm = f"-ref '{W}/t1_brain' -applyxfm -init '{mat}'"
    for k, mp in enumerate(c["mapas"], 1):
        sh(f"flirt -in '{F}/stats/zstat{k}' {xfm} -out '{W}/z_{k}'", log)
    sh(f"flirt -in '{F}/mask' {xfm} -interp nearestneighbour -out '{W}/mascara_t1'", log)
    sh(f"flirt -in '{F}/mean_func' {xfm} -out '{W}/media_t1'", log)
    for x in ("filtered_func_data.nii.gz", "stats/res4d.nii.gz"):   # lo grande que ya no se usa
        if os.path.exists(f"{F}/{x}"):
            os.remove(f"{F}/{x}")
    with open(f"{W}/listo.json", "w") as f:
        json.dump({"volumenes": nvol, "derivada": not c.get("tiempos")}, f)
    return False


# ---------------------------------------------------------------- comparación
def desfase_registro(c, S):
    """Milímetros entre el EPI de AFNI y el de FSL, los dos ya en el T1: media del desplazamiento en el cerebro que
    queda tras alinearlos con un movimiento rígido. También el Dice entre sus máscaras."""
    W, log = c["cache"], f"{S}/desfase_{c['clave']}.log"
    ref, mov = f"{S}/epi_afni_{c['clave']}.nii.gz", f"{S}/epi_fsl_{c['clave']}.nii.gz"
    sh(f"3dAFNItoNIFTI -overwrite -prefix '{ref}' '{c['epi_afni']}'", log)
    ri, ma = nib.load(ref), nib.load(c["mascara_afni"])
    A = a_rejilla(c["mascara_afni"], ma, 0) > 0
    rr = nib.Nifti1Image(np.where(A, a_rejilla(ref, ma, 1), 0).astype(np.float32), ma.affine)
    M = a_rejilla(f"{W}/mascara_t1.nii.gz", ma, 0) > 0
    mm = nib.Nifti1Image(np.where(M, a_rejilla(f"{W}/media_t1.nii.gz", ma, 1), 0).astype(np.float32), ma.affine)
    nib.save(rr, ref); nib.save(mm, mov)
    mat = f"{S}/desfase_{c['clave']}.mat"
    sh(f"flirt -in '{mov}' -ref '{ref}' -dof 6 -nosearch -cost normcorr -omat '{mat}'", log)
    T = np.loadtxt(mat)
    ijk = np.argwhere(A)[::50]
    z = np.array(ma.header.get_zooms()[:3], float)
    p = ijk * z   # flirt trabaja en mm de vóxel; el volteo de x no cambia la magnitud si se aplica a los dos
    if np.linalg.det(ma.affine) > 0:
        p[:, 0] = (ma.shape[0] - 1) * z[0] - p[:, 0]
    d = np.linalg.norm(p @ T[:3, :3].T + T[:3, 3] - p, axis=1)
    for f in (ref, mov):
        os.remove(f)
    return round(float(d.mean()), 2), round(2 * float((A & M).sum()) / max(int(A.sum() + M.sum()), 1), 3)


def aislados(propio, otro, vox_ml, dist, afin, z):
    """Clústeres de un programa que no tocan ninguno del otro (con vecindad completa)."""
    etq, n = label(propio, structure=np.ones((3, 3, 3)))
    if not n:
        return []
    tocan = set(np.unique(etq[otro & propio]))
    out = []
    tam = np.bincount(etq.ravel())
    for k in range(1, n + 1):
        ml = tam[k] * vox_ml
        if k in tocan or ml * 1000 < MIN_MM3:
            continue
        m = etq == k
        i = np.unravel_index(np.argmax(np.where(m, z, -np.inf)), z.shape)
        out.append({"ml": round(float(ml), 2), "z_max": round(float(z[i]), 2),
                    "pico_mm": [round(float(v), 1) for v in nib.affines.apply_affine(afin, i)],
                    "lesion_mm": round(float(dist[m].min()), 1) if dist is not None else None,
                    "ijk": [int(v) for v in i]})
    return sorted(out, key=lambda c: -c["ml"])


def comparar(t_par, z_par, umbral_t, gl, afin, zooms, dist=None, rois=None, fov=None):
    """Acuerdo entre el mapa de AFNI (t recortado) y el de FSL (z recortado), en la rejilla del T1."""
    vox = float(np.prod(zooms)) / 1000
    za = np.where(t_par != 0, stats.norm.isf(stats.t.sf(t_par, gl)), 0).clip(-12, 12).astype(np.float32)
    A, F = t_par > umbral_t, z_par > Z_UMBRAL
    acuerdo = (A + 2 * F.astype(np.uint8)).astype(np.uint8)
    ml = lambda m: round(float(m.sum()) * vox, 2)  # noqa: E731
    fov = (t_par != 0) & (z_par != 0) if fov is None else fov
    r = float(np.corrcoef(za[fov], z_par[fov])[0, 1]) if fov.sum() > 100 and za[fov].std() and z_par[fov].std() else None
    res = {"afni_ml": ml(A), "fsl_ml": ml(F), "ambos_ml": ml(A & F), "solo_afni_ml": ml(A & ~F), "solo_fsl_ml": ml(F & ~A),
           "dice": round(2 * float((A & F).sum()) / float(A.sum() + F.sum()), 2) if A.any() or F.any() else None,
           "r_sin_umbral": round(r, 2) if r is not None else None,
           "aislados_fsl": aislados(F, A, vox, dist, afin, z_par), "aislados_afni": aislados(A, F, vox, dist, afin, za)}
    if dist is not None:
        cerca = dist <= CERCA_MM
        res["lesion"] = {"afni_mm": round(float(dist[A].min()), 1) if A.any() else None,
                         "fsl_mm": round(float(dist[F].min()), 1) if F.any() else None, "radio_mm": CERCA_MM,
                         "solo_afni_ml": ml(A & ~F & cerca), "solo_fsl_ml": ml(F & ~A & cerca), "ambos_ml": ml(A & F & cerca)}
    if rois is not None:
        I, D = np.isin(rois, (1, 3)), np.isin(rois, (2, 4))
        li = {}
        for nombre, m, u in (("afni", t_par, umbral_t), ("fsl", z_par, Z_UMBRAL)):
            f = fila(m, I, D, u)
            li[nombre] = {"li": f["li_bootstrap"], "lado": f["lado"], "vox_izq": f["vox_izq"], "vox_der": f["vox_der"]}
        media = li_bootstrap((za + z_par) / 2, I, D).get("li")
        evaluable = any(v["lado"] != "no evaluable" for v in li.values())
        li["promedio"] = {"li": media, "lado": etiqueta(media) if evaluable else "no evaluable"}
        li["coinciden"] = li["afni"]["lado"] == li["fsl"]["lado"]
        res["li"] = li
    return acuerdo, res


def recortar(z, salida, e):
    """El mismo recorte y clúster mínimo del mapa oficial (enmascarar.py)."""
    cmd = [sys.executable, os.path.join(AQUI, "enmascarar.py"), "--tmap", z, "--mascara", e["parenquima"], "--salida", salida,
           "--umbral", f"{Z_UMBRAL:.4f}", "--cluster_mm3", str(MIN_MM3)]
    if e.get("lesion"):
        cmd += ["--lesion", e["lesion"], "--cerebro", e["cerebro"]]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


# ---------------------------------------------------------------- texto para el reporte
def notas(info, giro=lambda ijk: None):
    """Frases del acuerdo de un mapa. Cada una lleva, si procede, el punto del T1 al que mover la cruz."""
    out = []
    L = info.get("lesion")
    if L:
        out.append({"texto": f"A {L['radio_mm']} mm o menos de la lesión: ambos {L['ambos_ml']:g} mL, sólo AFNI {L['solo_afni_ml']:g} mL, "
                             f"sólo FSL {L['solo_fsl_ml']:g} mL."})
        if L["fsl_mm"] is not None and (L["afni_mm"] is None or L["fsl_mm"] < L["afni_mm"] - 1):
            otro = f"AFNI, a {L['afni_mm']:g} mm" if L["afni_mm"] is not None else "AFNI no marca nada"
            out.append({"texto": f"FSL marca activación a {L['fsl_mm']:g} mm de la lesión; {otro}. Las distancias del bisturí usan AFNI."})
    for clave, quien, otro in (("aislados_fsl", "FSL", "AFNI"), ("aislados_afni", "AFNI", "FSL")):
        # Uno por uno, lo cercano a la lesión y lo que pasa de medio mililitro (tres como mucho); el resto, sumado.
        cerca = lambda c: c["lesion_mm"] is not None and c["lesion_mm"] <= CERCA_MM  # noqa: E731
        orden = sorted(info[clave], key=lambda c: (not cerca(c), -c["ml"]))
        ver = [c for c in orden if cerca(c) or c["ml"] >= 0.5][:3]
        for c in ver:
            g = giro(c["ijk"])
            out.append({"texto": f"Sólo {quien}: {c['ml']:g} mL" + (f" en {g}" if g else "")
                        + (f", a {c['lesion_mm']:g} mm de la lesión" if c["lesion_mm"] is not None else "")
                        + f". {otro} no marca nada en contacto.", "mm": c["pico_mm"]})
        resto = orden[len(ver):]
        if resto:
            n = len(resto)
            out.append({"texto": f"Sólo {quien}: {n} {'clúster' if n == 1 else 'clústeres'} {'más' if ver else 'sin contacto con el otro mapa'}, "
                                 f"{sum(c['ml'] for c in resto):.1f} mL en total."})
    li = info.get("li")
    if li:
        def uno(n, v):
            return f"{n} {v['li']:+.2f} ({v['lado']})" if v["li"] is not None and v["lado"] != "no evaluable" else f"{n} no evaluable"
        out.append({"texto": "Lateralidad: " + ", ".join(uno(n, li[k]) for n, k in (("AFNI", "afni"), ("FSL", "fsl"), ("promedio de las z", "promedio")))
                    + (". Los programas no dan el mismo lado: no usar un solo número." if not li["coinciden"] else ".")})
    return out


def texto(sv):
    """Párrafo para el borrador del reporte estructurado."""
    comp = [v for v in sv["mapas"].values() if v.get("comparable")]
    if not comp:
        return ""
    t = "SEGUNDA VÍA (FSL FEAT)\nMismos datos analizados con otro programa. El mapa oficial es el de AFNI.\n"
    for v in comp:
        t += f"- {v['nombre']}: ambos {v['ambos_ml']:g} mL, sólo AFNI {v['solo_afni_ml']:g} mL, sólo FSL {v['solo_fsl_ml']:g} mL.\n"
        t += "".join(f"  {n['texto']}\n" for n in v.get("notas", []))
    return t + "La coincidencia entre programas apoya el procesamiento, no demuestra función. Lo que marca uno solo no se descarta."


def main():
    e, S = json.load(open(sys.argv[1])), os.path.abspath(sys.argv[2])
    os.makedirs(S, exist_ok=True)
    with ThreadPoolExecutor(min(3, len(e["corridas"]))) as ex:
        reutilizadas = list(ex.map(lambda c: correr_feat(c, e["anat"], e.get("sustancia_blanca")), e["corridas"]))
    ai = nib.load(e["anat"])
    zooms = ai.header.get_zooms()[:3]
    dist = None
    if e.get("lesion"):
        L = a_rejilla(e["lesion"], ai, 0) > 0
        dist = distance_transform_edt(~L, sampling=zooms) if L.any() else None
    rois = np.rint(a_rejilla(e["rois"], ai, 0)).astype(int) if e.get("rois") else None
    res = {"programa": "FSL FEAT", "umbral_z": round(Z_UMBRAL, 2), "min_cluster_mm3": MIN_MM3, "desfase_max_mm": DESFASE_MAX,
           "omitidas": e.get("omitidas") or [], "corridas": [], "mapas": {}}
    for c, reut in zip(e["corridas"], reutilizadas):
        desfase, dice_m = desfase_registro(c, S)
        ok = desfase <= DESFASE_MAX
        res["corridas"].append({"serie": c["serie"], "desfase_mm": desfase, "dice_mascaras": dice_m, "comparable": ok,
                                "reutilizada": reut, "tiempo_de_corte": bool(c.get("tiempos"))})
        for k, mp in enumerate(c["mapas"], 1):
            if not ok:
                res["mapas"][mp["lab"]] = {"nombre": mp["nombre"], "serie": c["serie"], "comparable": False}
                continue
            zp = f"{S}/z_{mp['lab']}_par.nii.gz"
            recortar(f"{c['cache']}/z_{k}.nii.gz", zp, e)
            acuerdo, info = comparar(a_rejilla(mp["par"], ai, 1), a_rejilla(zp, ai, 1), mp["umbral"], mp["gl"], ai.affine, zooms,
                                     dist, rois if mp["dominio"] == "lenguaje" else None)
            nib.save(nib.Nifti1Image(acuerdo, ai.affine), f"{S}/acuerdo_{mp['lab']}.nii.gz")
            res["mapas"][mp["lab"]] = {"nombre": mp["nombre"], "serie": c["serie"], "comparable": True,
                                       "archivo": f"acuerdo_{mp['lab']}.nii.gz", **info}
    with open(f"{S}/segunda_via.json", "w") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
