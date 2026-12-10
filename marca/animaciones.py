#!/usr/bin/env python3
"""Hoja de opciones de animación del logo de Elocuente (marca/animaciones.html). Cada opción dura ~2.4 s y
termina en el mismo lockup estático, así cualquiera puede ir al splash sin tocar el resto."""
import math, random, os
import generar_marca as g

A, B, RAD = g.A, g.B, g.RADIOS
P = g.PALETAS["oscuro"]
arco = lambda r, a=A, b=B: f"M{a[0]:.2f} {a[1]:.2f} A{r} {r} 0 1 0 {b[0]:.2f} {b[1]:.2f}"
RUTA = arco(RAD[1])
random.seed(7)


def fibras(extra=""):
    return "".join(f'<path class="f" style="--i:{i}" d="{arco(r)}" fill="none" stroke="{P["haz"]}" stroke-width="2.2" stroke-linecap="round"/>' for i, r in enumerate(RAD))


BARRA = f'<path class="b" d="M18 32 H42" stroke="{P["barra"]}" stroke-width="4" stroke-linecap="round"/>'
nodo = lambda p, c: f'<circle class="n {c}" cx="{p[0]:.2f}" cy="{p[1]:.2f}" r="4.4" fill="{P["nodo"]}" stroke="{P["fondo"]}" stroke-width="1.6"/>'
NODOS = nodo(A, "na") + nodo(B, "nb")


def pulso(ini, dur=1.0):
    return (f'<g class="pu"><circle r="5" opacity=".35"/><circle r="2.4"/>'
            f'<animateMotion dur="{dur}s" begin="{ini}s" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines=".6 0 .25 1" path="{RUTA}"/></g>')


def tracto():
    """Streamlines con color direccional (DEC) que se condensan en las tres fibras."""
    out = []
    for k in range(26):
        r = random.uniform(16.2, 25.5)
        ja = (A[0] + random.uniform(-1.5, 1.5), A[1] + random.uniform(-2.2, 2.2))
        jb = (B[0] + random.uniform(-2, 2), B[1] + random.uniform(-2, 2))
        col = random.choice(["#d9605a", "#62b86a", "#5b8def", "#62b86a", "#5b8def"])
        out.append(f'<path class="s" style="--d:{random.uniform(0, .55):.2f}s" d="{arco(r, ja, jb)}" fill="none" stroke="{col}" stroke-width=".9" stroke-linecap="round"/>')
    return "".join(out)


def blob(p, c):
    return (f'<circle class="bl {c}" cx="{p[0]:.2f}" cy="{p[1]:.2f}" r="9" fill="url(#calor)"/>')


DEFS = ('<defs><radialGradient id="calor"><stop offset="0" stop-color="#fff3a0"/><stop offset=".35" stop-color="#f7b23b"/>'
        '<stop offset=".7" stop-color="#e2502c" stop-opacity=".75"/><stop offset="1" stop-color="#b3201a" stop-opacity="0"/></radialGradient></defs>')


def lockup(o, svg_extra_antes="", svg_extra_despues=""):
    letras = "".join(f'<span style="--k:{k}">{c}</span>' for k, c in enumerate("elocuente"))
    return (f'<div class="lk {o}"><svg viewBox="0 0 64 64" overflow="visible">{DEFS}{svg_extra_antes}{BARRA}{fibras()}{NODOS}{svg_extra_despues}</svg>'
            f'<div class="pal">{letras}</div></div>')


OPC = [
    ("conduccion", "1 · Conducción", "La que ya tiene el splash. La cisura se traza, se enciende el nodo frontal, un pulso viaja por el arqueado hasta el temporal y entra el nombre.", lockup("conduccion", "", pulso(.5, 1.1))),
    ("tracto", "2 · Tractografía", "Aparecen ~26 streamlines con color direccional (rojo, verde, azul) como en una CSD real; se condensan en las tres fibras del logo y los nodos se encienden. «De los datos a la marca».", lockup("tracto", tracto())),
    ("bold", "3 · Activación", "Los nodos nacen como clusters BOLD en mapa de calor que laten, el haz los conecta y los blobs se contraen al punto ámbar. Une fMRI + tractos en un gesto.", lockup("bold", blob(A, "ba") + blob(B, "bb"))),
    ("habla", "4 · Habla", "El logo se arma rápido; el pulso recorre el arqueado y conforme avanza se «pronuncia» el nombre letra por letra; al llegar, el nodo temporal suelta ondas como de voz.", lockup("habla", "", pulso(.55, 1.2) + f'<circle class="ond o1" cx="{B[0]:.2f}" cy="{B[1]:.2f}" r="4.4" fill="none" stroke="{P["nodo"]}" stroke-width="1"/><circle class="ond o2" cx="{B[0]:.2f}" cy="{B[1]:.2f}" r="4.4" fill="none" stroke="{P["nodo"]}" stroke-width="1"/>')),
]

CSS = """
body { margin: 0; background: #0b0e10; color: #c9d0d4; font: 15px "Atkinson", system-ui, sans-serif; }
h1 { font-weight: 650; font-size: 21px; margin: 26px 32px 4px; color: #eef1f2; }
p.n { margin: 0 32px 18px; color: #7f898e; }
.g { display: grid; grid-template-columns: repeat(2, 1fr); gap: 2px; }
.c { background: #101417; padding: 22px 28px 26px; display: grid; grid-template-columns: 1fr auto; gap: 10px 18px; align-items: start; }
.c h2 { margin: 0; font-size: 16px; color: #eef1f2; font-weight: 650; }
.c .d { grid-column: 1 / -1; color: #8b959a; font-size: 13.5px; line-height: 1.45; max-width: 62ch; }
.esc { grid-column: 1 / -1; height: 190px; display: grid; place-items: center; cursor: pointer; }
button { background: #1d2328; color: #dfe5e8; border: 1px solid #2c343a; border-radius: 8px; padding: 5px 13px; font: inherit; font-size: 13px; cursor: pointer; }
.lk { display: flex; align-items: center; gap: 20px; }
.lk svg { width: 120px; height: 120px; }
.pal { font-size: 46px; font-weight: 650; color: #e4e8ea; line-height: 1; display: flex; }
.pal span { display: inline-block; }
.pu { fill: #f0a23c; opacity: 0; }
.f { stroke-dasharray: 140; stroke-dashoffset: 140; }
.n { transform-box: fill-box; transform-origin: center; transform: scale(0); }
.b { stroke-dasharray: 30; stroke-dashoffset: 30; }
@keyframes trazo { to { stroke-dashoffset: 0; } }
@keyframes pop { to { transform: scale(1); } }
@keyframes ver { to { opacity: 1; transform: none; } }
@keyframes pulso { 0%, 92% { opacity: 1; } 100% { opacity: 0; } }
.pal span { opacity: 0; transform: translateX(-6px); }

/* 1 conducción */
.conduccion .b { animation: trazo .45s ease-out .1s forwards; }
.conduccion .f { animation: trazo 1.1s cubic-bezier(.6,0,.25,1) forwards; animation-delay: calc(.5s + var(--i) * .09s); }
.conduccion .na { animation: pop .4s cubic-bezier(.3,1.6,.5,1) .35s forwards; }
.conduccion .nb { animation: pop .4s cubic-bezier(.3,1.6,.5,1) 1.55s forwards; }
.conduccion .pu { animation: pulso 1.1s linear .5s forwards; }
.conduccion .pal span { animation: ver .6s ease 1.3s forwards; }

/* 2 tractografía */
.tracto .s { stroke-dasharray: 150; stroke-dashoffset: 150; opacity: .75; animation: trazo .7s cubic-bezier(.5,0,.3,1) var(--d) forwards, sal .5s ease 1.05s forwards; }
@keyframes sal { to { opacity: 0; } }
.tracto .f { stroke-dashoffset: 0; opacity: 0; animation: f-cond .55s ease forwards; animation-delay: calc(1.0s + var(--i) * .06s); }
@keyframes f-cond { from { opacity: 0; stroke-width: 6; } to { opacity: 1; stroke-width: 2.2; } }
.tracto .n { animation: pop .4s cubic-bezier(.3,1.6,.5,1) 1.35s forwards; }
.tracto .b { animation: trazo .4s ease-out 1.45s forwards; }
.tracto .pal span { animation: ver .5s ease forwards; animation-delay: calc(1.5s + var(--k) * .03s); }

/* 3 activación */
.bold .bl { transform-box: fill-box; transform-origin: center; transform: scale(0); opacity: .95; }
.bold .ba { animation: bl-nace .5s ease-out .05s forwards, bl-late .5s ease-in-out .55s 2 alternate, bl-cierra .35s ease-in 1.55s forwards; }
.bold .bb { animation: bl-nace .5s ease-out .25s forwards, bl-late .5s ease-in-out .75s 2 alternate, bl-cierra .35s ease-in 1.6s forwards; }
@keyframes bl-nace { to { transform: scale(1); } }
@keyframes bl-late { from { transform: scale(1); } to { transform: scale(1.18); } }
@keyframes bl-cierra { from { transform: scale(1); opacity: .95; } to { transform: scale(.45); opacity: 0; } }
.bold .f { animation: trazo .9s cubic-bezier(.6,0,.25,1) forwards; animation-delay: calc(.6s + var(--i) * .08s); }
.bold .n { animation: pop .35s cubic-bezier(.3,1.6,.5,1) 1.6s forwards; }
.bold .b { animation: trazo .4s ease-out 1.5s forwards; }
.bold .pal span { animation: ver .55s ease 1.75s forwards; }

/* 4 habla */
.habla .b { animation: trazo .3s ease-out forwards; }
.habla .f { animation: trazo .45s ease-out forwards; animation-delay: calc(.1s + var(--i) * .05s); }
.habla .n { animation: pop .3s cubic-bezier(.3,1.6,.5,1) .3s forwards; }
.habla .pu { animation: pulso 1.2s linear .55s forwards; }
.habla .pal span { animation: hab .28s cubic-bezier(.3,1.5,.6,1) forwards; animation-delay: calc(.6s + var(--k) * .13s); transform: translateY(8px) scale(.7); }
@keyframes hab { to { opacity: 1; transform: none; } }
.habla .ond { transform-box: fill-box; transform-origin: center; opacity: 0; }
.habla .o1 { animation: onda .8s ease-out 1.75s; } .habla .o2 { animation: onda .8s ease-out 2.0s; }
@keyframes onda { 0% { opacity: .9; transform: scale(1); } 100% { opacity: 0; transform: scale(3.4); } }

@media (prefers-reduced-motion: reduce) { .esc * { animation: none !important; opacity: 1; stroke-dashoffset: 0 !important; transform: none !important; } .pu, .s, .bl, .ond { display: none; } }
"""

html = ['<!doctype html><html lang="es"><meta charset="utf-8"><title>Elocuente · animaciones del logo</title>',
        '<link rel="stylesheet" href="../app/fuentes/atkinson.css"><style>', CSS, '</style>',
        '<h1>Elocuente · cuatro animaciones del logo</h1><p class="n">Todas terminan en el mismo logo estático, en unos 2 s. Clic en la escena o en «Repetir».</p><div class="g">']
for o, tit, d, lk in OPC:
    html.append(f'<div class="c"><h2>{tit}</h2><button>Repetir</button><div class="d">{d}</div><div class="esc" data-o="{o}">{lk}</div></div>')
html.append('</div><script>document.querySelectorAll(".c").forEach(c=>{const e=c.querySelector(".esc"),h=e.innerHTML;const r=()=>{e.innerHTML="";requestAnimationFrame(()=>e.innerHTML=h)};c.querySelector("button").onclick=r;e.onclick=r;});</script></html>')
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "animaciones.html"), "w", encoding="utf-8").write("\n".join(html))
print("ok")
