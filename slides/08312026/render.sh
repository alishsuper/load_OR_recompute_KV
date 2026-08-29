#!/bin/bash
# Render every figure to png, or just the ones named.
#
#   ./render.sh                    # svg/ -> png/ AND questions/svg/ -> questions/png/
#   ./render.sh 03_gate_ladder     # just that one (deck or question, by name)
#
# svg/ and questions/svg/ are written by `tools/fig_0831.py`. Full refresh from the repo root:
#
#   .venv/bin/python tools/fig_0831.py && slides/08312026/render.sh
#
# `nice` because a measurement arm is often in flight on this box and the slow substrate
# state is host-side contention (backup B1) — rendering must not become part of it.
#
# Renderer constraints (ImageMagick convert, learned 08-27):
#   * no <tspan>            -- it overprints; use separate <text> with explicit x
#   * no marker-end         -- arrowheads must be explicit <polygon> triangles
#   * no stroke-dasharray   -- draw dashes as segments (Svg.dashed)
#   * no fill-opacity       -- blend the colour over white instead
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p png questions/png

render_one() {                    # $1 = svg path, $2 = png path
    nice -n 19 convert -density 130 -background white "$1" "$2"
    echo "rendered $1 -> $2"
}

if [ $# -eq 0 ]; then
    for f in svg/*.svg;           do render_one "$f" "png/$(basename "$f" .svg).png"; done
    for f in questions/svg/*.svg; do render_one "$f" "questions/png/$(basename "$f" .svg).png"; done
    exit 0
fi
for name in "$@"; do
    name="${name%.svg}"
    if   [ -f "svg/$name.svg" ];           then render_one "svg/$name.svg" "png/$name.png"
    elif [ -f "questions/svg/$name.svg" ]; then render_one "questions/svg/$name.svg" "questions/png/$name.png"
    else echo "no such figure: $name" >&2; exit 1
    fi
done
