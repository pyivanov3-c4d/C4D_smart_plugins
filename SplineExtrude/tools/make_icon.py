"""Render SplineExtrude's icon (res/icon.png + res/icon.svg).

The glyph is the operation itself: a spline running across the frame whose middle
segment has been pulled straight up (the two vertical strokes are the new bridges),
with the extruded pair marked by two knots. Mesher Pro blue #0198FC, transparent
background, bold enough to read at 32 px.

    python tools/make_icon.py
"""

import os

from PIL import Image, ImageDraw

BLUE = (1, 152, 252, 255)
SIZE = 512
STROKE = 46
KNOT = 21
SUPERSAMPLE = 4

# Spline path, in the 512 px frame: in from the left, up, across, down, out right.
PATH = [(44, 366), (206, 366), (206, 150), (310, 150), (310, 366), (472, 366)]
KNOTS = [(206, 366), (310, 366)]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "res")


def draw_png():
    scale = SUPERSAMPLE
    image = Image.new("RGBA", (SIZE * scale, SIZE * scale), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)

    path = [(x * scale, y * scale) for x, y in PATH]
    width = STROKE * scale
    pen.line(path, fill=BLUE, width=width, joint="curve")
    for point in path:  # round the ends and the corners that ImageDraw leaves square
        pen.ellipse((point[0] - width / 2, point[1] - width / 2,
                     point[0] + width / 2, point[1] + width / 2), fill=BLUE)

    radius = KNOT * scale
    for x, y in KNOTS:
        pen.ellipse((x * scale - radius, y * scale - radius,
                     x * scale + radius, y * scale + radius), fill=BLUE)

    image = image.resize((SIZE, SIZE), Image.LANCZOS)
    image.save(os.path.join(RES, "icon.png"))
    return image


def write_svg():
    points = " ".join("%d,%d" % point for point in PATH)
    knots = "\n".join(
        '  <circle cx="%d" cy="%d" r="%d" fill="#0198FC"/>' % (x, y, KNOT) for x, y in KNOTS
    )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">\n'
        '  <polyline points="%s" fill="none" stroke="#0198FC" stroke-width="%d"\n'
        '            stroke-linecap="round" stroke-linejoin="round"/>\n'
        "%s\n"
        "</svg>\n"
    ) % (points, STROKE, knots)
    with open(os.path.join(RES, "icon.svg"), "w", encoding="utf-8") as handle:
        handle.write(svg)


if __name__ == "__main__":
    os.makedirs(RES, exist_ok=True)
    icon = draw_png()
    write_svg()
    print("icon.png %s" % (icon.size,))
    print("icon.svg written")
