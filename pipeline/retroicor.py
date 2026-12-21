#!/usr/bin/env python3
"""RETROICOR (Glover 2000) desde el SCANPHYSLOG de Philips.

El registro fisiológico de Philips (SCANPHYSLOG*.log, se activa en el equipo con "physlog") es texto: líneas de
encabezado con "#" y columnas v1raw v2raw v1 v2 ppu resp gx gy gz mark (las versiones recientes añaden mark2). La
frecuencia es de 496 Hz en equipos recientes y 500 Hz en los viejos. La columna mark es hexadecimal; el bit 0x0020
marca el final del barrido, que es la referencia más fiable para alinear con las dinámicas (el método que usan
PhysIO y scanphyslog2bids): el inicio se calcula como final − volúmenes × TR.

Regresores (por volumen, a mitad de cada TR): seno y coseno de 1.º y 2.º armónico de la fase cardiaca y de la
respiratoria, 8 columnas. Van al GLM como regresores de ruido (afni_proc -regress_extra_ortvec). Sin orden de cortes
no se pueden hacer por corte, así que esta versión los hace por volumen; quita la mayor parte del ruido respiratorio
y una parte del cardiaco.

Uso: python retroicor.py --log SCANPHYSLOG.log --volumenes 120 --tr 3.0 --salida retroicor.1D [--hz 496]
Salida: retroicor.1D (volúmenes × 8) y retroicor.json (frecuencias, calidad de la señal, alineación).
"""
import argparse
import json

import numpy as np
from scipy.signal import butter, filtfilt, find_peaks


def leer(log):
    """Devuelve ppu, resp y mark (enteros) del SCANPHYSLOG."""
    filas = []
    for linea in open(log, errors="replace"):
        if linea.startswith("#") or not linea.strip():
            continue
        p = linea.split()
        if len(p) < 10:
            continue
        try:
            filas.append((float(p[4]), float(p[5]), int(p[9], 16)))
        except ValueError:
            continue
    a = np.array(filas)
    return a[:, 0], a[:, 1], a[:, 2].astype(int)


def fase_cardiaca(ppu, fs):
    b, a = butter(2, [0.6 / (fs / 2), 3.0 / (fs / 2)], btype="band")
    x = filtfilt(b, a, ppu - ppu.mean())
    picos, _ = find_peaks(x, distance=int(0.33 * fs), prominence=np.std(x) * 0.5)
    fase = np.full(len(x), np.nan)
    for p0, p1 in zip(picos[:-1], picos[1:]):
        fase[p0:p1] = 2 * np.pi * np.arange(p1 - p0) / (p1 - p0)
    return fase, picos


def fase_respiratoria(resp, fs):
    """Glover 2000: amplitud ecualizada por histograma, con el signo de la derivada (inspiración o espiración)."""
    b, a = butter(2, 1.0 / (fs / 2), btype="low")
    x = filtfilt(b, a, resp - resp.mean())
    x = (x - x.min()) / max(np.ptp(x), 1e-9)
    hist, bordes = np.histogram(x, bins=100)
    acum = np.cumsum(hist) / hist.sum()
    k = np.clip(np.digitize(x, bordes[1:-1]), 0, 99)
    d = np.gradient(filtfilt(*butter(2, 0.5 / (fs / 2), btype="low"), x))
    return np.pi * acum[k] * np.sign(d), x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True); ap.add_argument("--volumenes", type=int, required=True)
    ap.add_argument("--tr", type=float, required=True); ap.add_argument("--salida", required=True)
    ap.add_argument("--hz", type=float, default=496.0)
    a = ap.parse_args()
    fs = a.hz
    ppu, resp, mark = leer(a.log)
    fin = np.flatnonzero(mark & 0x20)
    if fin.size:
        i_fin, ref = int(fin[-1]), "marca de fin de barrido (0x0020)"
    else:
        i_fin, ref = len(ppu) - 1, "sin marca de fin: se asume que el registro termina con el barrido"
    i_ini = int(round(i_fin - a.volumenes * a.tr * fs))
    if i_ini < 0:
        raise SystemExit(f"el registro ({len(ppu) / fs:.0f} s) es más corto que la serie ({a.volumenes * a.tr:.0f} s)")
    fc, picos = fase_cardiaca(ppu, fs)
    fr, _ = fase_respiratoria(resp, fs)
    t = i_ini + ((np.arange(a.volumenes) + 0.5) * a.tr * fs).astype(int)
    cols = []
    for f in (fc[t], fr[t]):
        f = np.where(np.isfinite(f), f, 0.0)
        for m in (1, 2):
            cols += [np.sin(m * f), np.cos(m * f)]
    X = np.column_stack(cols)
    X -= X.mean(0)
    np.savetxt(a.salida, X, fmt="%.6f")
    pic = picos[(picos >= i_ini) & (picos <= i_fin)]
    rr = np.diff(pic) / fs
    lpm = 60 / np.median(rr) if rr.size else None
    b, a_ = butter(2, 1.0 / (fs / 2), btype="low")
    r = filtfilt(b, a_, resp - resp.mean())[i_ini:i_fin]
    espectro = np.abs(np.fft.rfft(r - r.mean()))
    fq = np.fft.rfftfreq(len(r), 1 / fs)
    banda = (fq > 0.1) & (fq < 0.7)
    rpm = 60 * float(fq[banda][np.argmax(espectro[banda])]) if banda.any() else None
    info = {"alineacion": ref, "inicio_s": round(i_ini / fs, 2), "duracion_s": round((i_fin - i_ini) / fs, 1),
            "frecuencia_cardiaca_lpm": round(lpm, 1) if lpm else None,
            "frecuencia_respiratoria_rpm": round(rpm, 1) if rpm else None,
            "latidos": int(pic.size), "fase_cardiaca_valida_pct": round(100 * float(np.isfinite(fc[t]).mean()), 1),
            "columnas": ["card1_sin", "card1_cos", "card2_sin", "card2_cos", "resp1_sin", "resp1_cos", "resp2_sin", "resp2_cos"]}
    plausible = (lpm is None or 40 <= lpm <= 140) and info["fase_cardiaca_valida_pct"] >= 80
    info["aviso"] = None if plausible else "señal de pulso dudosa: revisar el sensor antes de usar los regresores cardiacos"
    json.dump(info, open(a.salida.rsplit(".", 1)[0] + ".json", "w"), indent=1, ensure_ascii=False)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
