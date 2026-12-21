"""Regenera visor.html de estudios ya procesados (sin volver a correr AFNI).
Uso: python regenerar_visores.py resultados/sub-*"""
import sys, os, json, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visor

for d in sys.argv[1:]:
    r = json.load(open(f"{d}/resumen.json"))
    labs = subprocess.check_output(f"{os.path.expanduser('~/abin')}/3dinfo -label {d}/afni/stats.nii.gz",
                                   shell=True).decode().strip().split("|")
    nombres = list(r["picos"]["picos"].keys())
    stem = [l[:-len("_vs_resto#0_Tstat")] for l in labs if l.endswith("_vs_resto#0_Tstat")] or \
           [l[:-len("#0_Tstat")] for l in labs if l.endswith("#0_Tstat")]
    suf = "_vs_resto" if len(nombres) > 1 else ""
    dib = [] if r.get("contrastes") else [dict(nombre=n, it=labs.index(f"{s}{suf}#0_Tstat")) for n, s in zip(nombres, stem)]
    if r.get("contrastes"):
        dib = [dict(nombre=c["nombre"], it=labs.index(c["subbrick"])) for c in r["contrastes"]]
    visor.crear(f"{d}/afni", f"{d}/visor.html", dib, r["gl"], titulo=f"{r['estudio']} · {r['tarea']}",
                picos=r["picos"]["picos"])
    print("ok", d)
