#!/usr/bin/env bash
# Corre todas las pruebas que no necesitan el resonador ni la botonera, varias a la vez.
#   pruebas/correr_todo.sh [ruta de electron] [carpeta de módulos de node con playwright]
# Sin Electron se omiten las de escritorio y se dice cuáles. Los registros quedan en una carpeta temporal.
cd "$(dirname "$0")/.." || exit 1
PYWEB=${PYWEB:-$HOME/venvs/sketch/bin/python}; PYNII=${PYNII:-$HOME/venvs/dipy/bin/python}; PYVTK=${PYVTK:-$HOME/venvs/hnseg/bin/python}
PYFIG=${PYFIG:-$HOME/miniconda/envs/hippunfold24/bin/python}  # nibabel, scipy y matplotlib
SAL=$(mktemp -d); export PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1; [ -n "$2" ] && export NODE_PATH=$2
export SAL; LISTA=$SAL/lista
poner() { printf '%s\t%s\n' "$1" "$2" >> "$LISTA"; }
for f in pruebas/test_*.py; do
  n=$(basename "$f" .py); case $n in test_escena_cerebral) py=$PYVTK;; test_repetibilidad) py=$PYFIG;; *) py=$PYNII;; esac; poner "$n" "$py $f"
done
poner prueba_proyeccion "$PYWEB pruebas/prueba_proyeccion.py"
poner prueba_lumina "$PYWEB pruebas/prueba_lumina.py"
poner prueba_tr_vivo "$PYWEB pruebas/prueba_tr_vivo.py"
poner prueba_desempeno "$PYWEB pruebas/prueba_desempeno.py"
poner prueba_guia "$PYWEB pruebas/prueba_guia.py"
poner prueba_movimientos_web "env PYNII=$PYNII $PYWEB pruebas/prueba_movimientos_web.py"
poner prueba_dsi_web "env PYNII=$PYNII $PYWEB pruebas/prueba_dsi_web.py"
poner prueba_colores_web "env PYNII=$PYNII $PYWEB pruebas/prueba_colores_web.py"
poner prueba_elo "$PYWEB pruebas/prueba_elo.py"
poner prueba_espacio "$PYWEB pruebas/prueba_espacio.py $SAL/espacio"
poner prueba_paciente "$PYWEB pruebas/prueba_paciente.py $SAL/paciente"
poner prueba_manual "$PYWEB pruebas/prueba_manual.py app"
poner prueba_corrida "$PYWEB pruebas/prueba_corrida.py app $SAL/corrida"
poner prueba_editor "$PYWEB pruebas/prueba_editor.py app $SAL/editor"
if [ -x "$1" ]; then
  python3 -B escritorio/preparar.py "$SAL/arma" > "$SAL/arma.txt" 2>&1 || { cat "$SAL/arma.txt"; exit 1; }
  "$PYNII" -B herramientas/demo_escena.py --salida "$SAL/arma/app/demo3d.json" > "$SAL/demo.txt" 2>&1 || { cat "$SAL/demo.txt"; exit 1; }
  for f in pruebas/prueba_*.cjs; do [ "$f" = pruebas/prueba_dos_monitores.cjs ] || poner "$(basename "$f" .cjs)" "xvfb-run -a node $f $1 $SAL/arma/app"; done
  if command -v xfwm4 > /dev/null; then poner prueba_dos_monitores "xvfb-run -a -s '-screen 0 2304x800x24' node pruebas/prueba_dos_monitores.cjs $1 $SAL/arma/app"; else echo "Falta xfwm4: no se prueba dos monitores"; fi
else echo "Sin Electron: no se prueban $(ls pruebas/prueba_*.cjs | xargs -n1 basename | tr '\n' ' ')"; fi
una() { n=${1%%$'\t'*}; c=${1#*$'\t'}; i=$SECONDS
  if timeout 240 bash -c "$c" > "$SAL/$n.txt" 2>&1; then echo "OK    $n ($((SECONDS-i)) s)"; else echo "FALLA $n ($((SECONDS-i)) s): $SAL/$n.txt"; fi; }
export -f una
# La más larga primero, para que no quede sola al final.
{ grep '^prueba_escritorio' "$LISTA"; grep -v '^prueba_escritorio' "$LISTA"; } | tr '\n' '\0' | xargs -0 -P "${A_LA_VEZ:-8}" -I{} bash -c 'una "$1"' _ {} | tee "$SAL/resumen"
echo "Registros en $SAL"; ! grep -q ^FALLA "$SAL/resumen"
