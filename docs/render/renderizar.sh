#!/usr/bin/env bash
# Regenera las imágenes del README: mallas desde datos públicos y renders de Blender (Cycles, GPU si hay CUDA).
#   docs/render/renderizar.sh TRABAJO   (TRABAJO: carpeta temporal para mallas y PNG)
# Las imágenes finales se escriben en docs/img/ (JPG 4K), giro.webp y caja_pulso.webp (animaciones).
# AFNI: carpeta afni/ del caso de demostración ds000114 (la deja pipeline/suite_demo.sh), para las figuras del BOLD.
# CASO: el mismo caso procesado por la suite, para la figura de las etapas.
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"; RAIZ="$(dirname "$(dirname "$AQUI")")"; T="${1:?carpeta de trabajo}"
PY="${PY:-$HOME/miniconda/envs/hippunfold24/bin/python}"; BL="${BLENDER:-blender}"
D="$RAIZ/demo/reporte/datos"                       # OpenNeuro ds000114 sub-07 (CC0): tarea + difusión
R="${REPOSO:-$HOME/casos/suite/prueba_reposo}"     # OpenNeuro ds000030 sub-10159 (CC0): reposo, procesado con la suite
ANAT_R="${ANAT_REPOSO:?T1 sin cráneo del caso de reposo (t1_brain.nii.gz de la caché)}"
AFNI="${AFNI_DEMO:-$HOME/casos/demo_ds000114/sub-07_ses-test/afni}"
CASO="${CASO_DEMO:-$HOME/casos/suite/demo_bisturi}"   # caso de demostración ya procesado (con lesión simulada)
PYH="${PYH:-$HOME/venvs/hdlab/bin/python}"            # matplotlib, nibabel, scipy y pydicom
mkdir -p "$T/render" "$RAIZ/docs/img"
"$PY" "$AQUI/bold.py" pasos "$AFNI" "$D" "$RAIZ/docs/img/bold_pasos.png" es
"$PY" "$AQUI/bold.py" pasos "$AFNI" "$D" "$RAIZ/docs/img/bold_pasos_en.png" en
python3 "$AQUI/conexion.py" "$RAIZ/docs/img/conexion.svg" "$RAIZ/docs/img/conexion_en.svg"
"$PYH" "$AQUI/etapas.py" "$CASO" "$AFNI" "$RAIZ/docs/img/etapas.png" es
"$PYH" "$AQUI/etapas.py" "$CASO" "$AFNI" "$RAIZ/docs/img/etapas_en.png" en
rm -rf "$T/bold" && "$PY" "$AQUI/bold.py" senal "$AFNI" "$T/bold"
ffmpeg -loglevel error -y -framerate 15 -i "$T/bold/b_%04d.png" -vf "scale=1100:-1:flags=lanczos" \
  -c:v libwebp_anim -lossless 0 -q:v 75 -loop 0 -an "$RAIZ/docs/img/bold_senal.webp"
"$PY" "$AQUI/mallas.py" --anat "$D/anat.nii.gz" --umbral 3.35 \
  --mapa verbos="$D/t_verbos.nii.gz" --mapa dedos="$D/t_dedos.nii.gz" --mapa pie="$D/t_pie.nii.gz" --mapa labios="$D/t_labios.nii.gz" \
  --tck CST_izq="$D/CST_izq.tck" --tck CST_der="$D/CST_der.tck" --tck AF_izq="$D/AF_izq.tck" --tck AF_der="$D/AF_der.tck" \
  --bisturi dedos:CST_izq --salida "$T/mallas"
"$PY" "$AQUI/mallas.py" --anat "$ANAT_R" --umbral 3.29 \
  --mapa motor="$R/mapas/reposo0/r_motor_par.nii.gz" --mapa lenguaje="$R/mapas/reposo0/r_lenguaje_par.nii.gz" --salida "$T/mallas_reposo"
cp "$R/mapas/reposo0/reposo.json" "$T/mallas_reposo/"
for t in portada tractos superficie somatotopia bisturi; do
  "$BL" -b --factory-startup --python-exit-code 1 -P "$AQUI/escena.py" -- "$T/mallas" "$T/render" "$t" 3840 2160 160
done
"$BL" -b --factory-startup --python-exit-code 1 -P "$AQUI/escena.py" -- "$T/mallas_reposo" "$T/render" reposo 3840 2160 160
"$BL" -b --factory-startup --python-exit-code 1 -P "$AQUI/caja.py" -- "$T/render/caja.png" 3840 2160 160
for t in portada tractos superficie somatotopia bisturi reposo caja; do
  ffmpeg -loglevel error -y -i "$T/render/$t.png" -q:v 2 "$RAIZ/docs/img/$t.jpg"
done
rm -rf "$T/render/giro"
"$BL" -b --factory-startup --python-exit-code 1 -P "$AQUI/escena.py" -- "$T/mallas" "$T/render" giro120 1280 720 48
ffmpeg -loglevel error -y -framerate 30 -i "$T/render/giro/c_%04d.png" -vf "scale=960:-1:flags=lanczos" \
  -c:v libwebp_anim -lossless 0 -q:v 62 -compression_level 6 -loop 0 -an "$RAIZ/docs/img/giro.webp"
rm -rf "$T/render/pulso" && mkdir -p "$T/render/pulso"
"$BL" -b --factory-startup --python-exit-code 1 -P "$AQUI/caja.py" -- "$T/render/pulso" 1280 720 64 video
ffmpeg -loglevel error -y -framerate 30 -i "$T/render/pulso/f_%04d.png" -vf "scale=1100:-1:flags=lanczos" \
  -c:v libwebp_anim -lossless 0 -q:v 75 -loop 0 -an "$RAIZ/docs/img/caja_pulso.webp"
ls -la "$RAIZ/docs/img"
