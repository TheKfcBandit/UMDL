#!/usr/bin/env python3
"""Draw the menu icons embedded in the UMDL shortcut.

Each icon is a tile in one of iOS's system colours, lit from above, with a
white glyph in the manner of Apple's own symbols: one line weight, round
ends, round corners. The glyphs are drawn here, not copied. Everything is
drawn at 8x and scaled down for clean edges. Shortcuts crops contact photos
to a circle, so every glyph stays inside the centre of the tile.

    python tools/make_icons.py            # writes assets/icons/*.png
"""

import math
import os

from PIL import Image, ImageChops, ImageDraw

SIZE = 96
SCALE = 8
S = SIZE * SCALE
W = 5.6          # the one line weight, in icon units

BLUE = (10, 132, 255)
INDIGO = (94, 92, 230)
TEAL = (48, 176, 199)
GREEN = (52, 199, 89)
ORANGE = (255, 149, 0)
PINK = (255, 55, 95)
GRAY = (142, 142, 147)
RED = (255, 69, 58)
PURPLE = (175, 82, 222)
CYAN = (50, 173, 230)


def u(value):
    """Icon units (0-96) to supersampled pixels."""
    return value * SCALE


class Glyph:
    """A white shape built up on a mask; `ink=0` cuts out of it."""

    def __init__(self):
        self.mask = Image.new("L", (S, S), 0)
        self.draw = ImageDraw.Draw(self.mask)

    def dot(self, cx, cy, r, ink=255):
        self.draw.ellipse((u(cx - r), u(cy - r), u(cx + r), u(cy + r)), fill=ink)

    def line(self, points, width=W, ink=255):
        scaled = [(u(x), u(y)) for x, y in points]
        self.draw.line(scaled, fill=ink, width=round(u(width)), joint="curve")
        for x, y in points:   # round ends and round corners
            self.dot(x, y, width / 2, ink)

    def arc(self, cx, cy, r, start, end, width=W):
        """An arc from `start` to `end` degrees, clockwise, with round ends."""
        steps = max(8, int(abs(end - start) / 3))
        self.line([(cx + r * math.cos(math.radians(start + (end - start) * i / steps)),
                    cy + r * math.sin(math.radians(start + (end - start) * i / steps)))
                   for i in range(steps + 1)], width)

    def ring(self, cx, cy, r, width=W):
        self.arc(cx, cy, r, 0, 360, width)

    def box(self, left, top, right, bottom, radius, width=W):
        """The outline of a rounded rectangle."""
        self.draw.rounded_rectangle((u(left - width / 2), u(top - width / 2), u(right + width / 2), u(bottom + width / 2)),
                                    radius=u(radius + width / 2), fill=255)
        self.draw.rounded_rectangle((u(left + width / 2), u(top + width / 2), u(right - width / 2), u(bottom - width / 2)),
                                    radius=u(max(0.5, radius - width / 2)), fill=0)

    def head(self, tip, angle_deg, size=10, width=W):
        """An open arrowhead whose point sits at `tip`, pointing along angle_deg."""
        tx, ty = tip
        wings = []
        for turn in (145, -145):
            angle = math.radians(angle_deg + turn)
            wings.append((tx + size * math.cos(angle), ty + size * math.sin(angle)))
        self.line([wings[0], tip, wings[1]], width)

    def turning(self, cx, cy, r, start, end, head=9.5):
        """An arc that ends in an arrowhead, as on a reload button."""
        self.arc(cx, cy, r, start, end)
        tip = math.radians(end)
        self.head((cx + r * math.cos(tip), cy + r * math.sin(tip)), end + 90 + 12, size=head)


def download(g):       # an arrow into a tray
    g.line([(48, 24), (48, 56)])
    g.head((48, 57), 90, size=12)
    g.line([(29, 55), (29, 64), (35, 70), (61, 70), (67, 64), (67, 55)])


def resume(g):         # once round, clockwise
    g.turning(48, 49, 20, -40, 265)


def update(g):         # two arrows chasing each other
    g.turning(48, 48, 20, 200, 335, head=8.5)
    g.turning(48, 48, 20, 20, 155, head=8.5)


def gear(g):
    teeth, outer, root = 8, 25.5, 19.5
    points = []
    for i in range(teeth):
        mid = 360.0 * i / teeth
        for angle, radius in ((-14, root), (-8.5, outer), (8.5, outer), (14, root)):
            a = math.radians(mid + angle)
            points.append((48 + radius * math.cos(a), 48 + radius * math.sin(a)))
    g.draw.polygon([(u(x), u(y)) for x, y in points], fill=255)
    g.line(points + points[:1], width=3)      # rounds the teeth
    g.dot(48, 48, root + 0.5)
    g.dot(48, 48, 12.8, ink=0)
    g.dot(48, 48, 7.2)
    g.dot(48, 48, 3.4, ink=0)


def key(g):
    g.ring(37, 59, 10.5)
    g.line([(45, 51), (68, 28)])
    g.line([(59, 37), (65.5, 43.5)])
    g.line([(66, 30), (71, 35)])


def info(g):
    g.dot(48, 29.5, 4.6)
    g.line([(42.5, 43), (48, 43), (48, 68)], width=6.4)
    g.line([(41, 68), (55, 68)], width=6.4)


def pulse(g):
    g.line([(23, 50), (35, 50), (42, 32), (53, 67), (59, 50), (73, 50)])


def album(g):          # a photo: sun and hills
    g.box(26, 30, 70, 66, 8)
    g.dot(38, 42, 3.6)
    g.line([(29, 62), (41, 51), (48, 57), (56, 48), (67, 60)], width=4.6)


def corners(g):        # the four corners of a frame: picture size
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        cx, cy = 48 - 20 * sx, 48 - 18 * sy
        g.line([(cx, cy + 10 * sy), (cx, cy + 4 * sy), (cx + 4 * sx, cy), (cx + 11 * sx, cy)])
    g.dot(48, 48, 4.2)


def gauge(g):          # a dial and its needle: frames per second
    g.arc(48, 52, 22, 150, 390)
    g.line([(48, 52), (59, 38)])
    g.dot(48, 52, 4.6)


def stack(g):          # one card on top of two more
    g.box(29, 44, 67, 69, 7)
    g.line([(34, 35.5), (62, 35.5)])
    g.line([(39, 27), (57, 27)])


def swap(g):
    g.line([(28, 38), (66, 38)])
    g.head((68, 38), 0, size=10.5)
    g.line([(30, 58), (68, 58)])
    g.head((28, 58), 180, size=10.5)


def bell(g):
    g.draw.pieslice((u(33), u(28), u(63), u(62)), 180, 360, fill=255)
    g.draw.polygon([(u(33), u(44)), (u(63), u(44)), (u(65.5), u(60)), (u(30.5), u(60))], fill=255)
    g.line([(29, 62), (67, 62)], width=6.4)
    g.dot(48, 26.5, 3.4)
    g.arc(48, 66.5, 6.2, 25, 155, width=4.6)


def tick(g):
    g.line([(30, 50), (42.5, 62), (67, 35)], width=6.6)


def trash(g):
    g.line([(29, 35), (67, 35)])
    g.line([(41, 34), (43, 27), (53, 27), (55, 34)], width=4.8)
    g.line([(34, 37), (36.5, 66), (40, 70), (56, 70), (59.5, 66), (62, 37)])
    for x in (43.5, 52.5):
        g.line([(x, 45), (x, 60)], width=4.2)


ICONS = {
    "download": (download, BLUE),
    "resume": (resume, ORANGE),
    "settings": (gear, GRAY),
    "key": (key, PURPLE),
    "update": (update, GREEN),
    "info": (info, TEAL),
    "status": (pulse, CYAN),
    "resolution": (corners, CYAN),
    "fps": (gauge, ORANGE),
    "done": (tick, GREEN),
    "album": (album, PINK),
    "stack": (stack, ORANGE),
    "convert": (swap, INDIGO),
    "finish": (bell, GREEN),
    "reset": (trash, RED),
}


def tile(color):
    """The colour, a little lighter at the top and deeper at the bottom."""
    top = tuple(min(255, round(c + (255 - c) * 0.20)) for c in color)
    bottom = tuple(round(c * 0.90) for c in color)
    column = Image.new("RGB", (1, SIZE))
    for y in range(SIZE):
        t = y / (SIZE - 1.0)
        column.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return column.resize((SIZE, SIZE))


def render(painter, color):
    glyph = Glyph()
    painter(glyph)
    mask = glyph.mask.resize((SIZE, SIZE), Image.LANCZOS)
    image = tile(color)
    # A faint shadow under the glyph lifts it off the tile.
    shadow = ImageChops.offset(mask, 0, 1).point(lambda v: v * 0.16)
    image.paste((0, 0, 0), (0, 0), shadow)
    image.paste((255, 255, 255), (0, 0), mask)
    return image


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(root, "assets", "icons")
    os.makedirs(out, exist_ok=True)
    for name, (painter, color) in ICONS.items():
        image = render(painter, color).quantize(colors=96, dither=Image.Dither.NONE)
        image.save(os.path.join(out, name + ".png"))
    print("wrote %d icons to %s" % (len(ICONS), out))


if __name__ == "__main__":
    main()
