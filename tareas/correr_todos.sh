#!/bin/bash
# Corre el pipeline para todos los sujetos/sesiones de un dataset BIDS, N en paralelo,
# y al final arma el índice. Lanzar con systemd-run para que sobreviva a cierres de sesión:
#   systemd-run --user --unit=fmri-tareas bash pipeline/correr_todos.sh BIDS TAREA SALIDA "Finger=Dedos,..." [N]
set -u
BIDS=$1; TASK=$2; OUT=$3; NOMBRES=${4:-}; N=${5:-4}
AQUI=$(cd "$(dirname "$0")" && pwd)
PY=$HOME/miniconda/envs/hippunfold24/bin/python
HILOS=$(( $(nproc) / N )); [ $HILOS -lt 1 ] && HILOS=1
mkdir -p "$OUT"
lista=$(for f in "$BIDS"/sub-*/ses-*/func/*task-${TASK}_bold.nii.gz "$BIDS"/sub-*/func/*task-${TASK}_bold.nii.gz; do
  [ -f "$f" ] || continue
  s=$(basename "$f" | sed -E 's/^sub-([^_]+).*/\1/'); ses=$(basename "$f" | sed -nE 's/.*_ses-([^_]+).*/\1/p')
  echo "$s ${ses:--}"; done | sort -u)
echo "$(date '+%F %T') inicio: $(echo "$lista" | wc -l) estudios, $N en paralelo, $HILOS hilos c/u" | tee -a "$OUT/lote.log"
echo "$lista" | xargs -P "$N" -L 1 bash -c '
  s=$0; ses=$1; [ "$ses" = "-" ] && ses=""
  if "'"$PY"'" "'"$AQUI"'/fmri_tareas.py" --bids "'"$BIDS"'" --sub "$s" ${ses:+--ses "$ses"} --task "'"$TASK"'" \
       --out "'"$OUT"'" --nombres "'"$NOMBRES"'" --hilos '"$HILOS"' > /dev/null 2>&1; then
    echo "$(date "+%F %T") OK    sub-$s ${ses}" >> "'"$OUT"'/lote.log"
  else
    echo "$(date "+%F %T") FALLÓ sub-$s ${ses}" >> "'"$OUT"'/lote.log"
  fi'
"$PY" "$AQUI/indice.py" "$OUT" "${6:-fMRI de tareas · $TASK}" >> "$OUT/lote.log" 2>&1
echo "$(date '+%F %T') fin" >> "$OUT/lote.log"
