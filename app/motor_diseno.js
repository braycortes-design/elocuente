// Motor de diseño experimental para el copiloto.
// Simula el modelo lineal general (como SPM/AFNI/nilearn) a partir de un paradigma:
// HRF canónica de doble gamma, regresores muestreados al TR, deriva por coseno (filtro paso alto),
// eficiencia de cada contraste contra la línea base y t esperada según campo y tipo de tarea.
window.Diseno = (function () {
  const DT = 0.1; // resolución de la simulación (s)

  function lgamma(z) { // Lanczos
    const g = 7, c = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313,
      -176.61502916214059, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
    if (z < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * z)) - lgamma(1 - z);
    z -= 1; let x = c[0]; for (let i = 1; i < g + 2; i++) x += c[i] / (z + i);
    const t = z + g + 0.5; return 0.5 * Math.log(2 * Math.PI) + (z + 0.5) * Math.log(t) - t + Math.log(x);
  }
  const gpdf = (t, a) => (t <= 0 ? 0 : Math.exp((a - 1) * Math.log(t) - t - lgamma(a)));

  // HRF canónica de SPM: pico ~5 s, rebote negativo ~15 s, 32 s de largo.
  // Normalizada a suma 1: un bloque sostenido llega a una meseta de 1, así la amplitud del
  // regresor equivale directamente al % de cambio BOLD supuesto.
  const HRF = (() => {
    const h = []; for (let t = 0; t <= 32; t += DT) h.push(gpdf(t, 6) - gpdf(t, 16) / 6);
    const s = h.reduce((a, b) => a + b, 0); return h.map((v) => v / s);
  })();

  function convolucion(x) {
    const y = new Float64Array(x.length);
    for (let i = 0; i < x.length; i++) {
      if (!x[i]) continue;
      for (let k = 0; k < HRF.length && i + k < y.length; k++) y[i + k] += x[i] * HRF[k];
    }
    return y;
  }

  // Álgebra mínima: matrices como arreglos de filas.
  function xtx(X) {
    const p = X[0].length, M = Array.from({ length: p }, () => new Float64Array(p));
    for (const f of X) for (let a = 0; a < p; a++) { const fa = f[a]; if (!fa) continue; for (let b = a; b < p; b++) M[a][b] += fa * f[b]; }
    for (let a = 0; a < p; a++) for (let b = 0; b < a; b++) M[a][b] = M[b][a];
    return M;
  }
  function inversa(M) {
    const n = M.length, A = M.map((f, i) => { const r = new Float64Array(2 * n); r.set(f); r[n + i] = 1; return r; });
    for (let c = 0; c < n; c++) {
      let piv = c; for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[piv][c])) piv = r;
      if (Math.abs(A[piv][c]) < 1e-12) return null;
      [A[c], A[piv]] = [A[piv], A[c]];
      const d = A[c][c]; for (let k = 0; k < 2 * n; k++) A[c][k] /= d;
      for (let r = 0; r < n; r++) if (r !== c) { const f = A[r][c]; if (f) for (let k = 0; k < 2 * n; k++) A[r][k] -= f * A[c][k]; }
    }
    return A.map((f) => f.slice(n));
  }

  // Supuestos de señal y ruido por campo, para el VÓXEL de corteza tras suavizado de 6 mm (lo que decide
  // si el mapa clínico "sale"). Cambio BOLD de pico conservador por dominio.
  // tSNR a 3 T MEDIDO en un FE_EPI real del Ingenia 3T (R5.7.1, 32 canales, 3.5 mm, TR 2.11 s, 250 din.):
  // mediana en corteza 125 tras 6 mm (p25 99). La ficha actual es de 2 × 2 × 3 mm y TR 3 s: falta medir su tSNR. A 1.5 T aún es supuesto: medirlo con un reposo del Ambition X.
  const CAMPO = {
    "1.5": { tsnr: 100, medido: false, senal: { motor: 2.5, lenguaje: 1.0, visual: 3.0, memoria: 0.6, otro: 1.0 } },
    "3": { tsnr: 125, medido: true, senal: { motor: 3.5, lenguaje: 1.5, visual: 5.0, memoria: 1.0, otro: 1.5 } }
  };
  // La autocorrelación temporal infla el error respecto a ruido blanco. Con ruido real del Ingenia e
  // inyección de señal (preblanqueo AR(1)), la t observada fue ~40 % mayor que la predicha con 1.35;
  // 1.15 deja todavía ~15 % de margen conservador para pacientes que se mueven más que un voluntario.
  const PENALIZACION_AR = 1.15;
  const UMBRAL_T = 3.1;         // p < 0.001 sin corregir, umbral clínico habitual de partida

  const phi = (z) => 0.5 * (1 + erf(z / Math.SQRT2));
  function erf(x) { const s = Math.sign(x); x = Math.abs(x); const t = 1 / (1 + 0.3275911 * x);
    return s * (1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x)); }

  /**
   * analizar(paradigma, {tr, campo, dominio, corte_hp})
   * Devuelve condiciones con t esperada, potencia, varianza perdida en el filtro y avisos.
   */
  function analizar(par, op) {
    const tr = op.tr, campo = CAMPO[op.campo] || CAMPO["3"], hp = op.corte_hp || 128;
    const bloques = PF.expandir(par), total = PF.total(bloques);
    const nvol = Math.ceil(total / tr - 1e-9), n = Math.round(total / DT);
    // «reposo» y cualquier «control_*» son la línea base: el contraste es tarea − control.
    const esBase = (c) => c === "reposo" || c.startsWith("control");
    const conds = [...new Set(bloques.map((b) => b.condicion).filter((c) => !esBase(c)))];
    const avisos = [];

    // Regresores a alta resolución → convolución → muestreo al TR (a mitad del volumen).
    const regs = conds.map((c) => {
      const x = new Float64Array(n);
      for (const b of bloques) if (b.condicion === c) {
        const i0 = Math.round(b.inicio / DT), i1 = Math.min(n, Math.round((b.inicio + b.duracion) / DT));
        for (let i = i0; i < i1; i++) x[i] = 1;
      }
      const y = convolucion(x), s = new Float64Array(nvol);
      for (let v = 0; v < nvol; v++) s[v] = y[Math.min(n - 1, Math.round((v * tr + tr / 2) / DT))];
      return s;
    });

    // Deriva: constante + cosenos hasta el corte del filtro paso alto (igual que SPM).
    const nDct = Math.max(0, Math.floor(2 * nvol * tr / hp));
    const deriva = [];
    for (let k = 1; k <= nDct; k++) { const d = new Float64Array(nvol); for (let v = 0; v < nvol; v++) d[v] = Math.cos(Math.PI * k * (v + 0.5) / nvol); deriva.push(d); }

    const cols = [...regs, ...deriva, new Float64Array(nvol).fill(1)];
    const X = Array.from({ length: nvol }, (_, v) => cols.map((c) => c[v]));
    const inv = nvol > cols.length ? inversa(xtx(X)) : null;

    // Fracción de la varianza de cada regresor que se come el filtro (proyección sobre la deriva).
    function perdidaFiltro(r) {
      const m = r.reduce((a, b) => a + b, 0) / nvol, rc = r.map((v) => v - m);
      const var0 = rc.reduce((a, b) => a + b * b, 0);
      if (!deriva.length || !var0) return 0;
      let proy = 0; for (const d of deriva) { let num = 0, den = 0; for (let v = 0; v < nvol; v++) { num += rc[v] * d[v]; den += d[v] * d[v]; } proy += num * num / den; }
      return proy / var0;
    }

    const res = conds.map((c, j) => {
      const dominio = op.dominio_por_cond?.[c] || op.dominio || "otro";
      const senal = campo.senal[dominio] ?? campo.senal.otro;
      const varC = inv ? inv[j][j] : Infinity;
      const sigma = (100 / campo.tsnr) * PENALIZACION_AR; // ruido en % de señal
      const t = Number.isFinite(varC) ? senal / (sigma * Math.sqrt(varC)) : 0;
      const bl = bloques.filter((b) => b.condicion === c);
      return {
        condicion: c, dominio, n_bloques: bl.length,
        dur_media: bl.reduce((a, b) => a + b.duracion, 0) / bl.length,
        eficiencia: Number.isFinite(varC) ? 1 / varC : 0,
        t_esperada: t, potencia: phi(t - UMBRAL_T), perdida_filtro: perdidaFiltro(regs[j]),
        senal_supuesta: senal
      };
    });

    // Correlación entre regresores de tarea (colinealidad).
    let rmax = 0, par_r = null;
    for (let a = 0; a < regs.length; a++) for (let b = a + 1; b < regs.length; b++) {
      const r = corr(regs[a], regs[b]); if (Math.abs(r) > Math.abs(rmax)) { rmax = r; par_r = [conds[a], conds[b]]; }
    }

    // Avisos clínicos.
    if (bloques[0] && !esBase(bloques[0].condicion)) avisos.push({ nivel: "medio", txt: "Empieza con tarea: conviene un bloque de reposo inicial mientras la señal se estabiliza." });
    if (total > 420) avisos.push({ nivel: "medio", txt: `Dura ${PF.mmss(total)}: corridas de más de 7 min aumentan el movimiento y la fatiga.` });
    for (const r of res) {
      if (r.n_bloques < 4) avisos.push({ nivel: "alto", txt: `«${r.condicion}» tiene ${r.n_bloques} bloques: se recomiendan 4 o más.` });
      if (r.perdida_filtro > 0.2) avisos.push({ nivel: "alto", txt: `El filtro paso alto de ${hp} s elimina el ${Math.round(r.perdida_filtro * 100)} % de «${r.condicion}»: acorte los bloques o aumente el corte.` });
      if (r.dur_media < 10 && r.dominio !== "visual") avisos.push({ nivel: "bajo", txt: `Bloques de «${r.condicion}» de ${r.dur_media.toFixed(0)} s: por debajo de 10 s la respuesta no alcanza su meseta.` });
      if (r.potencia < 0.8) avisos.push({ nivel: "alto", txt: `«${r.condicion}»: potencia estimada ${Math.round(r.potencia * 100)} % a ${op.campo} T. Agregue ciclos o repita la corrida.` });
    }
    if (Math.abs(rmax) > 0.5) avisos.push({ nivel: "alto", txt: `«${par_r[0]}» y «${par_r[1]}» se parecen demasiado en el tiempo (r = ${rmax.toFixed(2)}): el contraste entre ellas será débil.` });
    const resto = total - nvol * tr;
    if (Math.abs(resto) > 1e-6) avisos.push({ nivel: "bajo", txt: `Se necesitan ${nvol} dinámicas. El paradigma termina ${(-resto).toFixed(3)} s antes del final del último TR. Deje que termine la adquisición.` });

    return { tr, campo: op.campo, total, nvol, n_cos: nDct, condiciones: res, r_max: rmax, avisos, regresores: regs, nombres: conds };
  }

  function corr(a, b) {
    const n = a.length, ma = a.reduce((s, v) => s + v, 0) / n, mb = b.reduce((s, v) => s + v, 0) / n;
    let sab = 0, saa = 0, sbb = 0; for (let i = 0; i < n; i++) { const x = a[i] - ma, y = b[i] - mb; sab += x * y; saa += x * x; sbb += y * y; }
    return saa && sbb ? sab / Math.sqrt(saa * sbb) : 0;
  }

  // Cuántos ciclos extra harían falta para llegar a la potencia buscada (t escala con √N).
  function ciclosParaPotencia(t, nBloques) {
    const tMeta = UMBRAL_T + 1.2816; // potencia 90 %: z(0.9) ≈ 1.28
    if (t <= 0) return null;
    return Math.max(nBloques, Math.ceil(nBloques * (tMeta / t) ** 2));
  }

  return { analizar, ciclosParaPotencia, HRF, DT, CAMPO, UMBRAL_T };
})();
