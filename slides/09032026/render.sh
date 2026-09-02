#!/bin/bash
# Render every figure to png, or just the ones named.
#
#   ./render.sh                    # svg/ -> png/
#   ./render.sh 06_crossover       # just that one
#
# svg/ is written by `tools/fig_0903.py`. Full refresh from the repo root:
#
#   .venv/bin/python tools/fig_0903.py && slides/09032026/render.sh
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
mkdir -p png

render_one() {                    # $1 = svg path, $2 = png path
    nice -n 19 convert -density 130 -background white "$1" "$2"
    echo "rendered $1 -> $2"
}

if [ $# -eq 0 ]; then
    for f in svg/*.svg; do render_one "$f" "png/$(basename "$f" .svg).png"; done
    exit 0
fi
for name in "$@"; do
    name="${name%.svg}"
    if [ -f "svg/$name.svg" ]; then render_one "svg/$name.svg" "png/$name.png"
    else echo "no such figure: $name" >&2; exit 1
    fi
done
