"""Regenerate the AssetCollect icon (Mesher Pro blue on transparency)."""

from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parent.parent
SCALE = 4
SIZE = 512
BLUE = (1, 152, 252, 255)


def box(coordinates):
    return tuple(int(value * SCALE) for value in coordinates)


canvas = Image.new("L", (SIZE * SCALE, SIZE * SCALE), 0)
draw = ImageDraw.Draw(canvas)
draw.rounded_rectangle(box((56, 112, 248, 228)), radius=28 * SCALE, fill=255)
draw.polygon(box((210, 124, 280, 124, 326, 184, 210, 184)), fill=255)
draw.rounded_rectangle(box((56, 168, 456, 448)), radius=40 * SCALE, fill=255)

draw.rounded_rectangle(box((234, 204, 278, 330)), radius=22 * SCALE, fill=0)
draw.polygon(box((180, 292, 332, 292, 256, 382)), fill=0)

mask = canvas.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
icon = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
icon.paste(BLUE, (0, 0, SIZE, SIZE), mask)
target = ROOT / "res" / "icon.png"
target.parent.mkdir(parents=True, exist_ok=True)
icon.save(target)
print("wrote", target)
