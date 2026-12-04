"""Generate the PencilIn logo, app icons and favicons.

The logo is drawn from simple shapes (below), so there's no source image to keep
in sync. Edit the shapes or colours here, then run (needs Pillow, a dev-only
dependency):

    pip install pillow
    python tools/make_icons.py

The mark: a calendar with a pencil inside it, "pencilling in" a date, in white
on a lime tile. All sizes are in a 100 x 100 box.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "static" / "icons"

APP_NAME = "PencilIn"
BLUE = "#d4f36b"  # the tile: highlighter lime, --accent in static/styles.css
INK = "#0c1f1e"   # the calendar and pencil: --ink
WORDMARK = "#0c1f1e"

TILE_RADIUS = 22
# Calendar: outer box, corner radius, header height, line width.
CAL_BOX = (20, 24, 80, 80)
CAL_RADIUS = 10
CAL_HEADER = 17
CAL_STROKE = 5.5
RINGS = [(33, 17, 38, 29), (62, 17, 67, 29)]  # binder rings sticking out of the top
# Pencil: the centre of its rounded back end, the angle it points (135° = down-left),
# body length, width, tip length, and where the gap before the tip-wood starts.
PENCIL_BACK = (63, 47.5)
PENCIL_ANGLE = 135
PENCIL_LENGTH = 22
PENCIL_WIDTH = 9.5
PENCIL_TIP = 8.5
PENCIL_FERRULE = 5.5

FONTS = [  # semibold sans for the wordmark image, tried in order
    "C:/Windows/Fonts/seguisb.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


# ---------------------------------------------------------------------------
# Shapes. Each is ("rect", x0, y0, x1, y1, radius, colour)
#                 ("poly", [(x, y), ...], colour)
#                 ("circle", cx, cy, r, colour)
# drawn in order. "bg" means the tile colour (used to cut gaps).
# ---------------------------------------------------------------------------

def _pencil_point(a: float, b: float) -> tuple[float, float]:
    """A point a units along the pencil from its back end, b units to the side."""
    t = math.radians(PENCIL_ANGLE)
    dx, dy = math.cos(t), math.sin(t)
    x, y = PENCIL_BACK
    return (round(x + dx * a - dy * b, 2), round(y + dy * a + dx * b, 2))


def glyph_shapes() -> list[tuple]:
    """The calendar and pencil, without the tile."""
    x0, y0, x1, y1 = CAL_BOX
    s = CAL_STROKE
    hw = PENCIL_WIDTH / 2
    p = _pencil_point
    f0, f1 = PENCIL_FERRULE, PENCIL_FERRULE + PENCIL_WIDTH * 0.28
    return [
        ("rect", x0, y0, x1, y1, CAL_RADIUS, INK),
        ("rect", x0 + s, y0 + CAL_HEADER, x1 - s, y1 - s, CAL_RADIUS - s, "bg"),
        *[("rect", *ring, (ring[2] - ring[0]) / 2, INK) for ring in RINGS],
        ("circle", *PENCIL_BACK, hw, INK),
        ("poly", [p(0, -hw), p(PENCIL_LENGTH, -hw), p(PENCIL_LENGTH + PENCIL_TIP, 0),
                  p(PENCIL_LENGTH, hw), p(0, hw)], INK),
        ("poly", [p(f0, -hw - 1), p(f1, -hw - 1), p(f1, hw + 1), p(f0, hw + 1)], "bg"),
    ]


def _colour(c: str, bg: str) -> str:
    return bg if c == "bg" else c


def render(size: int, *, tile: bool = True, full_bleed: bool = False, scale: float = 1.0) -> Image.Image:
    """Draw the mark at size x size px, supersampled for smooth edges.

    tile:       draw the rounded blue tile (transparent corners).
    full_bleed: fill the whole square blue instead (maskable / iOS icons).
    scale:      shrink the glyph around the centre (for safe zones).
    """
    ss = 8
    big = size * ss
    k = big / 100
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if full_bleed:
        d.rectangle((0, 0, big, big), fill=BLUE)
    elif tile:
        d.rounded_rectangle((0, 0, big - 1, big - 1), radius=TILE_RADIUS * k, fill=BLUE)

    def px(v: float, axis_centre: float = 50) -> float:
        return (axis_centre + (v - axis_centre) * scale) * k

    for shape in glyph_shapes():
        kind, *rest = shape
        if kind == "rect":
            x0, y0, x1, y1, r, c = rest
            d.rounded_rectangle((px(x0), px(y0), px(x1), px(y1)), radius=r * scale * k,
                                fill=_colour(c, BLUE))
        elif kind == "poly":
            pts, c = rest
            d.polygon([(px(x), px(y)) for x, y in pts], fill=_colour(c, BLUE))
        elif kind == "circle":
            cx, cy, r, c = rest
            d.ellipse((px(cx) - r * scale * k, px(cy) - r * scale * k,
                       px(cx) + r * scale * k, px(cy) + r * scale * k), fill=_colour(c, BLUE))
    return im.resize((size, size), Image.LANCZOS)


def svg() -> str:
    """The same mark as a small SVG, for crisp display inside the UI."""
    parts = [f'<rect width="100" height="100" rx="{TILE_RADIUS}" fill="{BLUE}"/>']
    for shape in glyph_shapes():
        kind, *rest = shape
        if kind == "rect":
            x0, y0, x1, y1, r, c = rest
            parts.append(f'<rect x="{x0:g}" y="{y0:g}" width="{x1 - x0:g}" height="{y1 - y0:g}" '
                         f'rx="{r:g}" fill="{_colour(c, BLUE)}"/>')
        elif kind == "poly":
            pts, c = rest
            points = " ".join(f"{x:g},{y:g}" for x, y in pts)
            parts.append(f'<polygon points="{points}" fill="{_colour(c, BLUE)}"/>')
        elif kind == "circle":
            cx, cy, r, c = rest
            parts.append(f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="{_colour(c, BLUE)}"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" role="img" '
            f'aria-label="{APP_NAME}">' + "".join(parts) + "</svg>\n")


def font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def badge(size: int = 96) -> Image.Image:
    """White calendar-and-pencil on transparent: the small monochrome icon Android
    shows in the status bar for notifications."""
    big = size * 8
    k = big / 100
    mask = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(mask)
    for shape in glyph_shapes():
        kind, *rest = shape
        fill = 0 if rest[-1] == "bg" else 255
        if kind == "rect":
            x0, y0, x1, y1, r, _ = rest
            d.rounded_rectangle((x0 * k, y0 * k, x1 * k, y1 * k), radius=r * k, fill=fill)
        elif kind == "poly":
            d.polygon([(x * k, y * k) for x, y in rest[0]], fill=fill)
        elif kind == "circle":
            cx, cy, r, _ = rest
            d.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), fill=fill)
    im = Image.new("RGBA", (big, big), (255, 255, 255, 0))
    im.putalpha(mask)
    return im.resize((size, size), Image.LANCZOS)


def lockup() -> Image.Image:
    """Mark with the name beside it, on transparent (for README / sharing)."""
    mark = render(160)
    f = font(92)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    l, t, r, b = probe.textbbox((0, 0), APP_NAME, font=f)
    gap = 36
    w, h = mark.width + gap + (r - l), mark.height
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    im.paste(mark, (0, 0), mark)
    ImageDraw.Draw(im).text((mark.width + gap - l, (h - (b - t)) // 2 - t), APP_NAME,
                            font=f, fill=WORDMARK)
    return im


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        render(size).save(OUT / f"icon-{size}.png", optimize=True)
        # Maskable: full-bleed, glyph inside the central 80% safe zone.
        render(size, full_bleed=True, scale=0.78).save(OUT / f"maskable-{size}.png", optimize=True)
    render(180, full_bleed=True, scale=0.9).convert("RGB").save(OUT / "apple-touch-icon.png", optimize=True)
    render(64).save(OUT / "favicon-64.png", optimize=True)
    render(32).save(OUT / "favicon-32.png", optimize=True)
    render(96).save(OUT / "logo-mark.png", optimize=True)
    (OUT / "logo-mark.svg").write_text(svg(), encoding="utf-8", newline="\n")
    lockup().save(OUT / "logo-lockup.png", optimize=True)
    badge().save(OUT / "badge-96.png", optimize=True)

    for p in sorted(OUT.iterdir()):
        if p.suffix == ".png":
            with Image.open(p) as im:
                print(f"{p.name:22} {im.size[0]}x{im.size[1]}  {p.stat().st_size // 1024} KB")
        else:
            print(f"{p.name:22} {p.stat().st_size} bytes")


if __name__ == "__main__":
    main()
