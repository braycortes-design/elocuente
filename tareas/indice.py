"""Índice HTML de todos los estudios procesados: métricas de calidad, picos y miniaturas,
con enlaces al visor, al reporte de nilearn, al control de calidad de AFNI y a las figuras.
Uso: python indice.py resultados [titulo]"""
import sys, os, json, glob, base64, html
AQUI = os.path.dirname(os.path.abspath(__file__))

R = os.path.abspath(sys.argv[1])
TITULO = sys.argv[2] if len(sys.argv) > 2 else "fMRI de tareas"
filas = []
for f in sorted(glob.glob(f"{R}/*/resumen.json")):
    filas.append((os.path.basename(os.path.dirname(f)), json.load(open(f))))


def alerta(r):
    """Banderas de calidad con umbrales habituales de afni_proc (ajustables)."""
    a = []
    if r["fraccion_censurada"] is not None and r["fraccion_censurada"] > 0.10: a.append("censura > 10 %")
    if r["desplazamiento_max_mm"] is not None and r["desplazamiento_max_mm"] > 3: a.append("movimiento > 3 mm")
    if r["dice_epi_t1"] is not None and r["dice_epi_t1"] < 0.75: a.append("revisar alineación")
    return a


conds = []
for _, r in filas:
    for k in r["picos"]["picos"]:
        if k not in conds: conds.append(k)
PALETA = ["#ff5a3c", "#3ddc84", "#4aa8ff", "#ffc53d", "#c77dff", "#2ee6d6"]

tarjetas = []
for sid, r in filas:
    mini = f"{R}/{sid}/figuras/miniatura.png"
    img = base64.b64encode(open(mini, "rb").read()).decode() if os.path.exists(mini) else ""
    picos = []
    for k, c in enumerate(conds):
        p = r["picos"]["picos"].get(c)
        if not p: continue
        txt = (f"t {p['t']:.1f} · {p['vol_mm3'] / 1000:.1f} mL · {p['hemisferio']}" if p["significativo"]
               else "sin clúster")
        picos.append(f'<div class="pico"><span style="color:{PALETA[k % 6]}">●</span> <b>{html.escape(c)}</b> {txt}</div>')
    al = alerta(r)
    est = '<span class="ok">sin alertas</span>' if not al else "".join(f'<span class="al">{x}</span>' for x in al)
    a = r["archivos"]
    tarjetas.append(f"""
<article>
  <a href="{sid}/visor.html"><img src="data:image/png;base64,{img}" alt=""></a>
  <div class="cuerpo">
    <h2>{html.escape(sid)}</h2>
    <div class="met">mov. medio {r['movimiento_medio_mm']:.2f} mm · máx {r['desplazamiento_max_mm']:.1f} mm ·
      censura {100 * r['fraccion_censurada']:.1f} % · TSNR {r['tsnr']:.0f} · Dice {r['dice_epi_t1']:.2f}</div>
    <div class="estado">{est}</div>
    {''.join(picos)}
    <nav><a href="{sid}/visor.html">Visor</a><a href="{sid}/figuras/1_mapa_axial.png">Cortes axiales</a>
      <a href="{sid}/figuras/2_tres_planos.png">Tres planos</a><a href="{sid}/{a['nilearn']}">Reporte nilearn</a>
      <a href="{sid}/{a['qc_afni']}">Calidad AFNI</a></nav>
  </div>
</article>""")

umbral = filas[0][1]["picos"] if filas else {}
FUENTES = "".join(
    f"@font-face{{font-family:'Nunito Sans';font-weight:{w};src:url(data:font/ttf;base64,"
    + base64.b64encode(open(f"{AQUI}/fuentes/NunitoSans-{n}.ttf", "rb").read()).decode() + ")}}"
    for n, w in (("Regular", 400), ("Bold", 700)))
pagina = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(TITULO)}</title>
<style>{FUENTES}
 body{{margin:0;background:#0a0a0b;color:#ddd;font-family:"Nunito Sans",system-ui,sans-serif}}
 header{{padding:28px 32px 10px}} h1{{margin:0;font-size:24px;color:#fff;font-weight:700}}
 header p{{margin:6px 0 0;color:#999;font-size:14px;max-width:900px;line-height:1.5}}
 main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(520px,1fr));gap:16px;padding:16px 32px 40px}}
 article{{display:flex;gap:14px;background:#121214;border:1px solid #1f1f23;border-radius:10px;padding:12px}}
 article img{{width:170px;height:170px;border-radius:6px;display:block}}
 h2{{margin:2px 0 6px;font-size:17px;color:#fff}} .met{{font-size:12.5px;color:#aaa;line-height:1.5}}
 .estado{{margin:6px 0}} .ok{{color:#7fd19b;font-size:12px}} .al{{color:#ffb347;font-size:12px;margin-right:8px}}
 .pico{{font-size:13px;margin:2px 0}} .pico b{{font-weight:700;margin-right:4px}}
 nav{{margin-top:8px;display:flex;flex-wrap:wrap;gap:6px}}
 nav a{{font-size:12px;color:#ddd;text-decoration:none;border:1px solid #2a2a2e;border-radius:5px;padding:3px 8px}}
 nav a:hover{{background:#1d1d21}}
</style></head><body>
<header><h1>{html.escape(TITULO)}</h1>
<p>{len(filas)} estudios. Análisis en el espacio de cada paciente sobre su propio T1 (afni_proc.py, modelo REML).
Mapas: p &lt; {umbral.get('p_bilateral', 0.001)} bilateral (t &gt; {umbral.get('umbral_t', '')}), clúster ≥ {umbral.get('min_cluster_mm3', 160)} mm³;
ver el contraste de cada condición en resumen.json. Volumen = clúster principal; hemisferio según coordenadas del escáner.</p></header>
<main>{''.join(tarjetas)}</main></body></html>"""
open(f"{R}/index.html", "w").write(pagina)
print("ok", f"{R}/index.html", len(filas), "estudios")
