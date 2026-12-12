#!/usr/bin/env python3
"""Draw the menu icons embedded in the UMDL shortcut.

Each icon is a glyph with no background, in the manner of the glyphs iOS
offers for a shortcut's own icon: solid shapes, round ends, round corners.
The glyphs are drawn here, not copied. Each has one of iOS's system colours,
a little lighter at the top. Everything is drawn at 8x and scaled down for
clean edges. Shortcuts crops contact photos to a circle, so every glyph
stays inside it.

    python tools/make_icons.py            # writes assets/icons/*.png
"""

import math
import os

from PIL import Image, ImageDraw

SIZE = 96
SCALE = 8
S = SIZE * SCALE
W = 8.5          # the line weight of the glyphs that are lines, in icon units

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
    """A shape built up on a mask; `ink=0` cuts out of it."""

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

    def shape(self, points, soften=3.0, ink=255):
        """A filled outline with its corners rounded off."""
        self.draw.polygon([(u(x), u(y)) for x, y in points], fill=ink)
        self.line(list(points) + [points[0]], soften, ink)

    def slab(self, left, top, right, bottom, radius, ink=255):
        self.draw.rounded_rectangle((u(left), u(top), u(right), u(bottom)), radius=u(radius), fill=ink)

    def arc(self, cx, cy, r, start, end, width=W, ink=255):
        """An arc from `start` to `end` degrees, clockwise, with round ends."""
        steps = max(8, int(abs(end - start) / 3))
        self.line([(cx + r * math.cos(math.radians(start + (end - start) * i / steps)),
                    cy + r * math.sin(math.radians(start + (end - start) * i / steps)))
                   for i in range(steps + 1)], width, ink)

    def head(self, tip, angle_deg, size=14, width=W, ink=255):
        """An open arrowhead whose point sits at `tip`, pointing along angle_deg."""
        tx, ty = tip
        wings = []
        for turn in (140, -140):
            angle = math.radians(angle_deg + turn)
            wings.append((tx + size * math.cos(angle), ty + size * math.sin(angle)))
        self.line([wings[0], tip, wings[1]], width, ink)

    def turning(self, cx, cy, r, start, end, head=14, width=W):
        """An arc that ends in an arrowhead, as on a reload button."""
        self.arc(cx, cy, r, start, end, width)
        tip = math.radians(end)
        self.head((cx + r * math.cos(tip), cy + r * math.sin(tip)), end + 90 + 14, head, width)


DISC = 38        # the radius of the glyphs that are a solid disc


def download(g):       # a disc with an arrow down cut out of it
    g.dot(48, 48, DISC)
    g.line([(48, 27), (48, 66)], 7.5, ink=0)
    g.head((48, 68), 90, 16, 7.5, ink=0)


def resume(g):         # once round, clockwise
    g.turning(48, 51, 27, -40, 258)


def update(g):         # two arrows chasing each other
    g.turning(48, 48, 28, 205, 328, head=12.5)
    g.turning(48, 48, 28, 25, 148, head=12.5)


def gear(g):
    teeth, outer, root = 8, 39, 30
    points = []
    for i in range(teeth):
        mid = 360.0 * i / teeth
        for angle, radius in ((-14, root), (-8.5, outer), (8.5, outer), (14, root)):
            a = math.radians(mid + angle)
            points.append((48 + radius * math.cos(a), 48 + radius * math.sin(a)))
    g.shape(points, 4)
    g.dot(48, 48, root + 0.5)
    g.dot(48, 48, 19.5, ink=0)
    g.dot(48, 48, 11.5)
    g.dot(48, 48, 5, ink=0)


def key(g):
    g.dot(33, 63, 19)
    g.dot(28, 68, 6, ink=0)
    g.line([(44, 52), (77, 19)], 10)
    g.line([(61, 35), (70, 44)], 8.5)
    g.line([(72, 24), (79.5, 31.5)], 8.5)


def info(g):           # a disc with an i cut out of it
    g.dot(48, 48, DISC)
    g.dot(48, 28.5, 5.6, ink=0)
    g.line([(42, 43), (48.5, 43), (48.5, 68)], 7.4, ink=0)
    g.line([(40.5, 68), (56.5, 68)], 7.4, ink=0)


def pulse(g):          # a heartbeat cut out of a tile
    g.slab(11, 13, 85, 83, 17)
    g.line([(20, 50), (33, 50), (41, 30), (53, 68), (60, 50), (76, 50)], 6.6, ink=0)


def album(g):          # a photo: sun and hills
    g.slab(9, 17, 87, 79, 14)
    g.dot(31, 37, 7, ink=0)
    g.line([(16, 68), (35, 50), (46, 60), (60, 44), (80, 64)], 6.2, ink=0)


def corners(g):        # the four corners of a frame: picture size
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        cx, cy = 48 - 31 * sx, 48 - 28 * sy
        g.line([(cx, cy + 16 * sy), (cx, cy + 6 * sy), (cx + 6 * sx, cy), (cx + 18 * sx, cy)])
    g.dot(48, 48, 7)


def gauge(g):          # a dial and its needle: frames per second
    g.dot(48, 48, DISC)
    for mark in (180, 225, 270, 315, 360):
        a = math.radians(mark)
        g.dot(48 + 28 * math.cos(a), 54 + 28 * math.sin(a), 3.3, ink=0)
    g.line([(48, 54), (62, 36)], 6.6, ink=0)
    g.dot(48, 54, 8.5, ink=0)
    g.dot(48, 54, 4)


def stack(g):          # one card on top of two more
    g.slab(13, 39, 83, 85, 13)
    g.line([(25, 27.5), (71, 27.5)], 8)
    g.line([(35, 15), (61, 15)], 8)


def swap(g):
    g.line([(13, 34), (72, 34)])
    g.head((79, 34), 0, 16)
    g.line([(24, 63), (83, 63)])
    g.head((17, 63), 180, 16)


def bell(g):
    g.draw.pieslice((u(24), u(14), u(72), u(70)), 180, 360, fill=255)
    g.shape([(24, 41), (72, 41), (77, 66), (19, 66)], 2)
    g.line([(17, 69), (79, 69)], 9.5)
    g.dot(48, 12.5, 5.2)
    g.arc(48, 76, 8.5, 25, 155, 7)


def tick(g):           # a disc with a tick cut out of it
    g.dot(48, 48, DISC)
    g.line([(31, 50), (43, 62), (66, 36)], 8, ink=0)


def trash(g):
    g.line([(15, 27), (81, 27)], 9)
    g.line([(37, 25), (40, 14), (56, 14), (59, 25)], 7)
    g.shape([(22, 37), (74, 37), (70, 79), (63, 86), (33, 86), (26, 79)], 4)
    for x in (40, 56):
        g.line([(x, 49), (x, 73)], 5.4, ink=0)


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


def shade(color):
    """The colour, a little lighter at the top and deeper at the bottom."""
    top = tuple(min(255, round(c + (255 - c) * 0.22)) for c in color)
    bottom = tuple(round(c * 0.92) for c in color)
    column = Image.new("RGB", (1, SIZE))
    for y in range(SIZE):
        t = y / (SIZE - 1.0)
        column.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    return column.resize((SIZE, SIZE))


def render(painter, color):
    glyph = Glyph()
    painter(glyph)
    image = shade(color).convert("RGBA")
    image.putalpha(glyph.mask.resize((SIZE, SIZE), Image.LANCZOS))
    return image


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = os.path.join(root, "assets", "icons")
    os.makedirs(out, exist_ok=True)
    for name, (painter, color) in ICONS.items():
        render(painter, color).save(os.path.join(out, name + ".png"))
    print("wrote %d icons to %s" % (len(ICONS), out))


if __name__ == "__main__":
    main()
