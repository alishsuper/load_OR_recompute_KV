#!/bin/bash
# Re-render every figure, or just the ones named.
#
#   ./render.sh                  # all of svg/*.svg -> png/
#   ./render.sh 07_mechanism     # just that one
#
# Two constraints of this renderer, learned the hard way (see README):
#   * no <tspan>      -- it overprints; use separate <text> with explicit x
#   * no marker-end   -- arrowheads must be explicit <polygon> triangles
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p png
targets=("$@")
if [ ${#targets[@]} -eq 0 ]; then
    targets=()
    for f in svg/*.svg; do targets+=("$(basename "$f" .svg)"); done
fi
for name in "${targets[@]}"; do
    src="svg/${name%.svg}.svg"
    [ -f "$src" ] || { echo "no such figure: $src" >&2; exit 1; }
    convert -density 130 -background white "$src" "png/${name%.svg}.png"
    echo "rendered ${name%.svg}"
done
