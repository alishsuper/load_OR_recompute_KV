#!/usr/bin/env python3
"""Turn the deck SVGs into an editable PowerPoint: one slide per figure, every element a native shape.

    svg2pptx.py out.pptx fig1.svg [fig2.svg ...]

The figure generators (fig_0831 / fig_0903 / fig_0905) write a deliberately small SVG dialect —
<rect>, <text>, <line>, <polygon>, <polyline>, <circle>, all with absolute coordinates, no groups,
no transforms, no <tspan>, no opacity — so each element maps onto one PowerPoint shape that can be
moved, restyled and retyped:

    <rect>      -> rectangle (rounded when rx > 0), solid fill, optional outline
    <text>      -> a text box with no margins and no wrapping, aligned the way the SVG anchors it
    <line>      -> a straight connector; a run of short collinear segments (Svg.dashed) becomes ONE
                   dashed connector; a line followed by its arrowhead polygon becomes ONE connector
                   with a triangle arrow end
    <polygon>   -> a closed freeform (diamonds, remaining arrowheads)
    <polyline>  -> an open freeform with no fill
    <circle>    -> an oval

Geometry: the 1280x720 px canvas becomes a 13.333 x 7.5 in (16:9) slide at 96 px/in, so a px is
9525 EMU and a font of N px is 0.75 N pt. The SVG's aria-label goes into the slide notes.
"""
import math
import os
import sys
import xml.etree.ElementTree as ET

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

NS = "{http://www.w3.org/2000/svg}"
PX = 9525                       # EMU per px at 96 px/in
FONT = "Arial"                  # metric-compatible with the Helvetica the png renderer uses
ASCENT = 0.905                  # Arial's ascent, em: the baseline sits this far below the box top
CHAR_EM = {"normal": 0.55, "bold": 0.58}   # the generators' own width estimate, em per character
DASH_GAP_MAX = 12               # px: consecutive collinear segments closer than this are one dashed line
ARROW_REACH = 3.5               # an arrowhead tip within this many head-sizes of the line end belongs to it


def _emu(px):
    return Emu(int(round(px * PX)))


def _rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _f(el, name, default=0.0):
    return float(el.get(name, default))


def _pts(el):
    raw = el.get("points", "").replace(",", " ").split()
    return [(float(raw[i]), float(raw[i + 1])) for i in range(0, len(raw), 2)]


# ------------------------------------------------------------------ parse into a flat op list
def parse(svg_path):
    """The figure as a list of (kind, dict) in document order; the white canvas rect is dropped."""
    root = ET.parse(svg_path).getroot()
    title = root.get("aria-label", os.path.basename(svg_path))
    ops = []
    for el in root:
        tag = el.tag.replace(NS, "")
        if tag == "rect":
            d = dict(x=_f(el, "x"), y=_f(el, "y"), w=_f(el, "width"), h=_f(el, "height"),
                     rx=_f(el, "rx"), fill=el.get("fill"), stroke=el.get("stroke"),
                     sw=_f(el, "stroke-width", 1.0))
            if d["x"] == 0 and d["y"] == 0 and d["w"] >= 1280 and d["h"] >= 720 and d["fill"] == "#ffffff":
                continue                                    # the canvas: the slide is already white
            ops.append(("rect", d))
        elif tag == "text":
            ops.append(("text", dict(x=_f(el, "x"), y=_f(el, "y"), size=_f(el, "font-size", 16),
                                     anchor=el.get("text-anchor", "start"), fill=el.get("fill", "#000000"),
                                     weight=el.get("font-weight", "normal"),
                                     spacing=_f(el, "letter-spacing", 0.0), s=el.text or "")))
        elif tag == "line":
            ops.append(("line", dict(x1=_f(el, "x1"), y1=_f(el, "y1"), x2=_f(el, "x2"), y2=_f(el, "y2"),
                                     stroke=el.get("stroke", "#000000"), sw=_f(el, "stroke-width", 1.0))))
        elif tag == "polygon":
            ops.append(("polygon", dict(pts=_pts(el), fill=el.get("fill", "#000000"))))
        elif tag == "polyline":
            ops.append(("polyline", dict(pts=_pts(el), stroke=el.get("stroke", "#000000"),
                                         sw=_f(el, "stroke-width", 2.0))))
        elif tag == "circle":
            ops.append(("circle", dict(cx=_f(el, "cx"), cy=_f(el, "cy"), r=_f(el, "r"),
                                       fill=el.get("fill", "#000000"))))
        else:
            raise SystemExit(f"{svg_path}: unsupported element <{tag}> — the dialect is rect/text/line/"
                             f"polygon/polyline/circle")
    return title, ops


# ------------------------------------------------------------------ merge what the generators split up
def _collinear(a, b):
    """b continues a: same stroke, same direction, its start within DASH_GAP_MAX of a's end."""
    if a["stroke"] != b["stroke"] or abs(a["sw"] - b["sw"]) > 1e-6:
        return False
    ax, ay = a["x2"] - a["x1"], a["y2"] - a["y1"]
    bx, by = b["x2"] - b["x1"], b["y2"] - b["y1"]
    la, lb = math.hypot(ax, ay), math.hypot(bx, by)
    if la == 0 or lb == 0:
        return False
    cos = (ax * bx + ay * by) / (la * lb)
    gap = math.hypot(b["x1"] - a["x2"], b["y1"] - a["y2"])
    cross = abs(ax * (b["y1"] - a["y1"]) - ay * (b["x1"] - a["x1"])) / la
    return cos > 0.999 and gap <= DASH_GAP_MAX and cross < 0.5


def _arrow_tip(line, poly):
    """If `poly` is the arrowhead this line was drawn with, the tip point; else None."""
    pts = poly["pts"]
    if len(pts) != 3 or poly["fill"] != line["stroke"]:
        return None
    sx, sy = line["x1"], line["y1"]
    tip = max(pts, key=lambda p: math.hypot(p[0] - sx, p[1] - sy))
    size = max(math.hypot(p[0] - q[0], p[1] - q[1]) for p in pts for q in pts) / 2
    ex, ey = line["x2"], line["y2"]
    if math.hypot(tip[0] - ex, tip[1] - ey) > ARROW_REACH * max(size, 1.0):
        return None
    # the tip must lie ahead of the line's end, along its direction
    dx, dy = ex - sx, ey - sy
    if (tip[0] - ex) * dx + (tip[1] - ey) * dy < 0:
        return None
    return tip


def merge(ops):
    """Dashed runs -> one dashed line; line + arrowhead -> one arrow. Order is preserved."""
    out, i = [], 0
    while i < len(ops):
        kind, d = ops[i]
        if kind != "line":
            out.append((kind, d))
            i += 1
            continue
        run = [d]
        j = i + 1
        while j < len(ops) and ops[j][0] == "line" and _collinear(run[-1], ops[j][1]):
            run.append(ops[j][1])
            j += 1
        if len(run) >= 3:
            out.append(("line", dict(run[0], x2=run[-1]["x2"], y2=run[-1]["y2"], dashed=True)))
            i = j
            continue
        if j < len(ops) and ops[j][0] == "polygon":
            tip = _arrow_tip(d, ops[j][1])
            if tip is not None:
                out.append(("line", dict(d, x2=tip[0], y2=tip[1], arrow=True)))
                i = j + 1
                continue
        out.append(("line", d))
        i += 1
    return out


# ------------------------------------------------------------------ emit shapes
def _plain(shape):
    """Drop the theme style python-pptx attaches (its effectRef paints a shadow in some renderers)
    and pin an empty effect list: what you see is only the explicit fill and outline."""
    for st in shape._element.xpath("./p:style"):
        st.getparent().remove(st)
    sp = shape._element.spPr
    if not sp.xpath("./a:effectLst"):
        sp.append(sp.makeelement(qn("a:effectLst"), {}))
    return shape


def _outline(shape, stroke, sw, dashed=False):
    if stroke:
        shape.line.color.rgb = _rgb(stroke)
        shape.line.width = Pt(sw * 0.75)
        if dashed:
            ln = shape.line._get_or_add_ln()
            prst = ln.makeelement(qn("a:prstDash"), {"val": "dash"})
            ln.append(prst)
    else:
        shape.line.fill.background()


def add_rect(shapes, d):
    kind = MSO_SHAPE.ROUNDED_RECTANGLE if d["rx"] > 0 else MSO_SHAPE.RECTANGLE
    sh = shapes.add_shape(kind, _emu(d["x"]), _emu(d["y"]), _emu(d["w"]), _emu(d["h"]))
    if d["rx"] > 0:
        sh.adjustments[0] = min(0.5, d["rx"] / max(1.0, min(d["w"], d["h"])))
    sh.fill.solid()
    sh.fill.fore_color.rgb = _rgb(d["fill"])
    _outline(sh, d["stroke"], d["sw"])
    return _plain(sh)


def add_text(shapes, d):
    size, s = d["size"], d["s"]
    em = CHAR_EM["bold" if d["weight"] == "bold" else "normal"]
    width = len(s) * (size * em + d["spacing"]) + size * 0.6
    height = size * 1.3
    x = d["x"]
    left = x if d["anchor"] == "start" else x - width if d["anchor"] == "end" else x - width / 2
    top = d["y"] - size * ASCENT
    tb = shapes.add_textbox(_emu(left), _emu(top), _emu(width), _emu(height))
    tf = tb.text_frame
    tf.word_wrap = False
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = {"start": PP_ALIGN.LEFT, "middle": PP_ALIGN.CENTER, "end": PP_ALIGN.RIGHT}[d["anchor"]]
    run = p.add_run()
    run.text = s
    run.font.name = FONT
    run.font.size = Pt(size * 0.75)
    run.font.bold = d["weight"] == "bold"
    run.font.color.rgb = _rgb(d["fill"])
    if d["spacing"]:
        run.font._element.set("spc", str(int(round(d["spacing"] * 75))))    # hundredths of a point
    return tb


def add_line(shapes, d):
    c = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, _emu(d["x1"]), _emu(d["y1"]), _emu(d["x2"]), _emu(d["y2"]))
    _outline(c, d["stroke"], d["sw"], d.get("dashed", False))
    if d.get("arrow"):
        ln = c.line._get_or_add_ln()
        ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "lg", "len": "lg"}))
    return _plain(c)


def add_freeform(shapes, pts, fill=None, stroke=None, sw=1.0, close=True):
    ff = shapes.build_freeform(_emu(pts[0][0]), _emu(pts[0][1]), scale=1.0)
    ff.add_line_segments([(_emu(x), _emu(y)) for x, y in pts[1:]], close=close)
    sh = ff.convert_to_shape()
    if fill:
        sh.fill.solid()
        sh.fill.fore_color.rgb = _rgb(fill)
    else:
        sh.fill.background()
    _outline(sh, stroke, sw)
    return _plain(sh)


def add_circle(shapes, d):
    sh = shapes.add_shape(MSO_SHAPE.OVAL, _emu(d["cx"] - d["r"]), _emu(d["cy"] - d["r"]),
                          _emu(2 * d["r"]), _emu(2 * d["r"]))
    sh.fill.solid()
    sh.fill.fore_color.rgb = _rgb(d["fill"])
    _outline(sh, None, 0)
    return _plain(sh)


def add_slide(prs, svg_path):
    title, ops = parse(svg_path)
    slide = prs.slides.add_slide(prs.slide_layouts[6])          # blank
    shapes = slide.shapes
    for kind, d in merge(ops):
        if kind == "rect":
            add_rect(shapes, d)
        elif kind == "text":
            add_text(shapes, d)
        elif kind == "line":
            add_line(shapes, d)
        elif kind == "polygon":
            add_freeform(shapes, d["pts"], fill=d["fill"], close=True)
        elif kind == "polyline":
            add_freeform(shapes, d["pts"], stroke=d["stroke"], sw=d["sw"], close=False)
        elif kind == "circle":
            add_circle(shapes, d)
    slide.notes_slide.notes_text_frame.text = f"{os.path.basename(svg_path)}\n{title}"
    return slide


def build(out_path, svg_paths):
    prs = Presentation()
    prs.slide_width, prs.slide_height = _emu(1280), _emu(720)
    for p in svg_paths:
        add_slide(prs, p)
    prs.save(out_path)
    return len(svg_paths)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    n = build(argv[0], argv[1:])
    print(f"wrote {argv[0]}: {n} slide(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
