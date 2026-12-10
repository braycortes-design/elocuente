#!/bin/bash
# Demo de la suite prequirúrgica de punta a punta con datos públicos (OpenNeuro ds000114, sujeto 07),
# por el mismo camino que usa la consola: suite.py con un caso armado desde suite.manifiesto_demo().
# Pasos: fMRI motor y lenguaje (AFNI) -> parénquima (FAST) -> lateralidad (FNIRT + bootstrap) -> tractos (DIPY) -> DICOM -> reporte.
# Uso: bash suite_demo.sh  [CASO=~/casos/suite/demo_cli]
# Datos: ds000114 de OpenNeuro en SUITE_DEMO_BIDS (por defecto ~/datos/ds000114):
#   aws s3 sync --no-sign-request s3://openneuro.org/ds000114 ~/datos/ds000114 --exclude "*" --include "sub-07/ses-test/*" --include "*.json" --include "*.tsv" --include "dwi.bv*"
# Si existe la corrida previa (~/casos/demo_ds000114/blur4) se siembra en la caché y tarda segundos;
# si no, calcula todo (AFNI, FSL y DIPY).
set -euo pipefail
AQUI=$(cd "$(dirname "$0")" && pwd)
PYD=${SUITE_PYD:-$HOME/venvs/dipy/bin/python}
CASO=${CASO:-$HOME/casos/suite/demo_cli}
[ -d "$HOME/casos/demo_ds000114/blur4" ] && $PYD "$AQUI/suite.py" --sembrar-demo
mkdir -p "$CASO"
$PYD -c "
import json, sys; sys.path.insert(0, '$AQUI'); import suite
m = suite.manifiesto_demo(); m['id'] = 'demo_cli'
json.dump(m, open('$CASO/caso.json', 'w'), indent=1, ensure_ascii=False)"
$PYD -W ignore "$AQUI/suite.py" "$CASO"
echo "Reporte: $CASO/reporte/index.html (servir con: python3 -m http.server -d $CASO/reporte 8770)"
