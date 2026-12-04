#!/bin/bash
# Render a deck folder's figures: svg/ -> png/ and editable pptx/, then deck.pptx (one slide per figure, in file-name order).
#
#   tools/figures/render_deck.sh slides/11022026               # every figure, then deck.pptx
#   tools/figures/render_deck.sh slides/11022026 05_decision_1_in_steps   # just these
#
# svg/ is written by tools/figures/fig_1019.py (`.venv/bin/python3 tools/figures/fig_1019.py slides/11022026`). The pptx is built by
# tools/figures/svg2pptx.py (python-pptx in .venv): every box, line, arrow and text is a native PowerPoint shape. PNGs need
# ImageMagick's `convert`. `nice`, because a measurement may be running on the same box.
# A tracked copy of the deck folder's own render.sh (the deck folder, slides/, is gitignored).
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
DECK="${1:?usage: tools/figures/render_deck.sh <deck folder> [figure ...]}"; shift
cd "$DECK"
PY="$REPO/.venv/bin/python"
mkdir -p png pptx
render_one() {
    nice -n 19 convert -density 130 -background white "svg/$1.svg" "png/$1.png"
    nice -n 19 "$PY" "$REPO/tools/figures/svg2pptx.py" "pptx/$1.pptx" "svg/$1.svg" >/dev/null
    echo "rendered svg/$1.svg -> png/$1.png, pptx/$1.pptx"
}
if [ $# -eq 0 ]; then
    mapfile -t SVGS < <(printf '%s\n' svg/*.svg | LC_ALL=C sort)      # byte order = display order (the file names carry it)
    for f in "${SVGS[@]}"; do render_one "$(basename "$f" .svg)"; done
    nice -n 19 "$PY" "$REPO/tools/figures/svg2pptx.py" deck.pptx "${SVGS[@]}"
    echo "wrote $DECK/deck.pptx"
else
    for n in "$@"; do render_one "$n"; done
fi
