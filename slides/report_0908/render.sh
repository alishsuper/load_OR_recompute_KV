#!/bin/bash
# Render every figure to png and to an editable pptx, or just the ones named.
#
#   ./render.sh                    # svg/ -> png/ and pptx/, then deck.pptx (every figure, one slide each)
#   ./render.sh 01a_decision_existing      # just that one (png + pptx/01a_decision_existing.pptx)
#
# svg/ is written by `tools/fig_0908.py`. Full refresh from the repo root:
#
#   .venv/bin/python tools/fig_0908.py && slides/report_0908/render.sh
#
# The pptx is built by `tools/svg2pptx.py` (needs python-pptx in .venv): every box, line, arrow
# and text on the figure is a native PowerPoint shape, so the deck can be edited element by element.
#
# `nice` because a measurement arm is often in flight on this box and the slow substrate
# state is host-side contention — rendering must not become part of it.
#
# Renderer constraints (ImageMagick convert, learned 08-27):
#   * no <tspan>            -- it overprints; use separate <text> with explicit x
#   * no marker-end         -- arrowheads must be explicit <polygon> triangles
#   * no stroke-dasharray   -- draw dashes as segments (Svg.dashed)
#   * no fill-opacity       -- blend the colour over white instead
set -euo pipefail
cd "$(dirname "$0")"
REPO="$(cd ../.. && pwd)"
PY="$REPO/.venv/bin/python"
mkdir -p png pptx

render_one() {                    # $1 = figure name (no extension)
    nice -n 19 convert -density 130 -background white "svg/$1.svg" "png/$1.png"
    nice -n 19 "$PY" "$REPO/tools/svg2pptx.py" "pptx/$1.pptx" "svg/$1.svg" >/dev/null
    echo "rendered svg/$1.svg -> png/$1.png, pptx/$1.pptx"
}

if [ $# -eq 0 ]; then
    for f in svg/*.svg; do render_one "$(basename "$f" .svg)"; done
    nice -n 19 "$PY" "$REPO/tools/svg2pptx.py" deck.pptx svg/*.svg
    exit 0
fi
for name in "$@"; do
    name="${name%.svg}"
    if [ -f "svg/$name.svg" ]; then render_one "$name"
    else echo "no such figure: $name" >&2; exit 1
    fi
done
