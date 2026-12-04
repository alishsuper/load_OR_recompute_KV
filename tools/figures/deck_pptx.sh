#!/bin/bash
# Build <deck>/deck.pptx in the deck's order (tools/figures/fig_1109.py --order <deck>: the main part, the papers, the appendix divider, the appendix).
# 11-08 (the user): the earlier models' result slides sit in an appendix; a sorted glob can no longer give the order.
#   usage: tools/figures/deck_pptx.sh [deck_dir]      (default slides/11162026)
set -e
cd "$(dirname "$0")/../.." || exit 1
DK=${1:-slides/11162026}
mapfile -t S < <(.venv/bin/python3 tools/figures/fig_1109.py --order "$DK")
[ "${#S[@]}" -gt 0 ] || { echo "no slides in $DK"; exit 1; }
nice -n 19 .venv/bin/python tools/figures/svg2pptx.py "$DK/deck.pptx" "${S[@]}"
