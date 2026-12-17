#!/usr/bin/env python3
"""World's Worst Alarm Clock: Wake the Cat.

Pure-stdlib cartoon renderer. The gag: the impossibly sleepy orange cat has
moved INTO the alarm clock and sleeps curled inside its face like a hammock,
while the clock strains, sweats and rings both bells around it. No text,
no numbers, no captions anywhere in the picture.

Writes one 1024x1024 PNG to /output/entry.png (or $MAKEFUN_OUTPUT_DIR).
"""
import math
import os
import struct
import zlib

SS = 2                      # supersample factor for anti-aliasing
W = 1024 * SS
H = 1024 * SS

# palette (r, g, b)
WALL_TOP = (255, 226, 178)
WALL_BOT = (255, 199, 148)
TABLE = (146, 92, 58)
TABLE_DARK = (116, 70, 42)
RED = (214, 48, 49)
RED_DARK = (168, 32, 38)
CREAM = (255, 248, 230)
GOLD = (245, 176, 65)
GOLD_DARK = (203, 132, 34)
INK = (43, 32, 38)
ORANGE = (244, 141, 52)
ORANGE_DARK = (214, 104, 30)
ORANGE_PALE = (255, 205, 150)
PINK = (244, 140, 150)
WHITE = (255, 255, 255)
BLUE = (92, 168, 224)
TEAL = (64, 170, 164)


class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    def set(self, x, y, color):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            self.px[i:i + 3] = bytes(color)

    def blend(self, x, y, color, alpha):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            for k in range(3):
                self.px[i + k] = int(self.px[i + k] * (1 - alpha)
                                     + color[k] * alpha)


def s(v):
    return v * SS


class Painter:
    """Filled-shape painter in 1024-space, rasterised at supersample."""

    def __init__(self, canvas):
        self.c = canvas

    def _fill(self, bbox, inside, color, alpha=1.0):
        x0, y0, x1, y1 = bbox
        for yy in range(max(0, int(s(y0))), min(H, int(s(y1)) + 1)):
            fy = yy / SS
            for xx in range(max(0, int(s(x0))), min(W, int(s(x1)) + 1)):
                if inside(xx / SS, fy):
                    if alpha >= 1.0:
                        self.c.set(xx, yy, color)
                    else:
                        self.c.blend(xx, yy, color, alpha)

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        self._fill((x0, y0, x1, y1),
                   lambda x, y: x0 <= x <= x1 and y0 <= y <= y1,
                   color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0):
        cosr, sinr = math.cos(rot), math.sin(rot)
        reach = max(rx, ry) + 2

        def inside(x, y):
            dx, dy = x - cx, y - cy
            u = dx * cosr + dy * sinr
            v = -dx * sinr + dy * cosr
            return (u / rx) ** 2 + (v / ry) ** 2 <= 1.0
        self._fill((cx - reach, cy - reach, cx + reach, cy + reach),
                   inside, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def ring(self, cx, cy, r_out, r_in, color, alpha=1.0):
        def inside(x, y):
            d2 = (x - cx) ** 2 + (y - cy) ** 2
            return r_in * r_in <= d2 <= r_out * r_out
        self._fill((cx - r_out - 2, cy - r_out - 2,
                    cx + r_out + 2, cy + r_out + 2), inside, color, alpha)

    def poly(self, pts, color, alpha=1.0):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]

        def inside(x, y):
            hit = False
            j = len(pts) - 1
            for i in range(len(pts)):
                xi, yi = pts[i]
                xj, yj = pts[j]
                if (yi > y) != (yj > y):
                    if x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                        hit = not hit
                j = i
            return hit
        self._fill((min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2),
                   inside, color, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=1.0):
        length = math.hypot(x1 - x0, y1 - y0) or 1.0
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        half = width / 2.0

        def inside(x, y):
            dx, dy = x - x0, y - y0
            t = dx * ux + dy * uy
            t = max(0.0, min(length, t))
            px, py = x0 + ux * t, y0 + uy * t
            return (x - px) ** 2 + (y - py) ** 2 <= half * half
        pad = half + 2
        self._fill((min(x0, x1) - pad, min(y0, y1) - pad,
                    max(x0, x1) + pad, max(y0, y1) + pad),
                   inside, color, alpha)

    def arc(self, cx, cy, r, a0, a1, width, color, alpha=1.0):
        half = width / 2.0

        def inside(x, y):
            d = math.hypot(x - cx, y - cy)
            if abs(d - r) > half:
                return False
            ang = math.degrees(math.atan2(y - cy, x - cx)) % 360
            lo, hi = a0 % 360, a1 % 360
            if lo <= hi:
                return lo <= ang <= hi
            return ang >= lo or ang <= hi
        pad = r + half + 2
        self._fill((cx - pad, cy - pad, cx + pad, cy + pad),
                   inside, color, alpha)

    def curve(self, pts, width, color, alpha=1.0):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, color, alpha)


def bezier(p0, p1, p2, steps=24):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        pts.append((x, y))
    return pts


def draw_background(p):
    for yy in range(H):
        t = yy / H
        color = tuple(int(WALL_TOP[k] * (1 - t) + WALL_BOT[k] * t)
                      for k in range(3))
        row = bytes(color) * W
        p.c.px[yy * W * 3:(yy + 1) * W * 3] = row
    # rising sun, upper right: the morning the cat is ignoring
    for ang in range(-70, 81, 25):
        rad = math.radians(ang)
        p.line(880 + math.cos(rad) * 78, 150 + math.sin(rad) * 78,
               880 + math.cos(rad) * 112, 150 + math.sin(rad) * 112,
               13, (255, 196, 84))
    p.circle(880, 150, 64, (255, 214, 120))
    p.circle(880, 150, 48, (255, 196, 84))
    # bedside table the clock is rattling on
    p.rect(0, 852, 1024, 1024, TABLE)
    p.rect(0, 852, 1024, 884, TABLE_DARK)
    p.ellipse(470, 884, 360, 34, (0, 0, 0), alpha=0.18)


def draw_bell(p, cx, cy, tilt):
    # gold twin bell, tilted outward, with a hammer ball between the pair
    p.ellipse(cx, cy, 96, 62, GOLD_DARK, rot=tilt)
    p.ellipse(cx, cy - 8, 88, 54, GOLD, rot=tilt)
    # darker bell mouth along the underside so it reads as a bell, not a disc
    p.ellipse(cx + math.sin(tilt) * 30, cy + math.cos(tilt) * 30,
              72, 30, GOLD_DARK, rot=tilt)
    p.ellipse(cx - 26, cy - 26, 34, 16, (255, 222, 150), rot=tilt)
    p.circle(cx, cy - 44, 13, GOLD_DARK)


def draw_clock(p):
    cx, cy, r = 462, 508, 306
    # flailing arms behind the body
    p.curve(bezier((196, 520), (96, 470), (74, 372)), 30, RED_DARK)
    p.circle(74, 360, 34, RED)
    p.curve(bezier((728, 520), (836, 560), (884, 668)), 30, RED_DARK)
    p.circle(888, 682, 34, RED)
    # kicking legs
    p.line(356, 788, 316, 884, 34, RED_DARK)
    p.ellipse(300, 896, 56, 24, INK)
    p.line(566, 788, 636, 872, 34, RED_DARK)
    p.ellipse(662, 880, 56, 24, INK, rot=-0.25)
    # bells + vibrating sound arcs
    draw_bell(p, 268, 196, -0.55)
    draw_bell(p, 656, 196, 0.55)
    p.line(462, 222, 462, 168, 20, INK)
    p.circle(462, 156, 30, RED)
    for rr in (128, 172):
        p.arc(268, 196, rr, 150, 235, 13, INK, alpha=0.55)
        p.arc(656, 196, rr, 305, 30, 13, INK, alpha=0.55)
    # body and face
    p.circle(cx, cy, r, RED_DARK)
    p.circle(cx, cy - 6, r - 8, RED)
    p.circle(cx, cy, r - 44, CREAM)
    # hour dots only -- no numerals, no text
    for i in range(12):
        ang = math.radians(i * 30)
        dx, dy = math.sin(ang), -math.cos(ang)
        big = (i % 3 == 0)
        p.circle(cx + dx * 224, cy + dy * 224, 15 if big else 9,
                 RED if big else INK)
    # wilted, exhausted clock hands drooping behind the cat
    p.curve(bezier((cx, cy), (cx + 92, cy - 66), (cx + 150, cy + 6)),
            22, INK)
    p.curve(bezier((cx, cy), (cx - 60, cy - 96), (cx - 30, cy - 168)),
            16, INK)
    # bulging strained eyes above the cat, staring down at it
    for ex in (cx - 92, cx + 92):
        p.ellipse(ex, cy - 188, 46, 54, WHITE)
        p.ring(ex, cy - 188, 50, 44, INK)
        p.circle(ex, cy - 164, 17, INK)
        p.circle(ex + 6, cy - 172, 6, WHITE)
    # raised panicked brows
    p.curve(bezier((cx - 142, cy - 262), (cx - 92, cy - 292),
                   (cx - 42, cy - 262)), 15, INK)
    p.curve(bezier((cx + 42, cy - 262), (cx + 92, cy - 292),
                   (cx + 142, cy - 262)), 15, INK)
    # wide-open screaming mouth squeezed below the cat
    p.ellipse(cx + 128, cy + 232, 40, 30, INK, rot=0.3)
    p.ellipse(cx + 138, cy + 244, 24, 14, PINK, rot=0.3)
    # sweat drops flying off
    for dx, dy, rr in ((-330, -150, 17), (-356, -40, 13), (336, -130, 16),
                       (362, -16, 12), (-300, 90, 12), (318, 110, 13)):
        p.ellipse(cx + dx, cy + dy, rr * 0.72, rr, BLUE, rot=dx / 900.0)


def draw_cat(p):
    # curled body filling the clock face like a hammock
    p.ellipse(478, 572, 238, 168, ORANGE_DARK)
    p.ellipse(472, 560, 232, 162, ORANGE)
    # cream belly crescent
    p.ellipse(500, 618, 168, 104, ORANGE_PALE)
    p.ellipse(500, 596, 168, 104, ORANGE)
    # back stripes
    for i, ang in enumerate((-0.9, -0.55, -0.2, 0.15, 0.5)):
        bx = 472 + math.sin(ang) * 196
        by = 560 - math.cos(ang) * 138
        p.line(bx, by, bx - math.sin(ang) * 34, by + 40, 17, ORANGE_DARK)
    # tail spilling out over the right rim, tip twitching in its sleep
    p.curve(bezier((676, 620), (806, 640), (820, 520)), 52, ORANGE)
    p.curve(bezier((676, 620), (806, 640), (820, 520)), 52, ORANGE)
    for tx, ty in ((762, 636), (806, 596), (820, 548)):
        p.line(tx - 20, ty - 14, tx + 16, ty + 18, 15, ORANGE_DARK)
    p.circle(820, 512, 30, ORANGE_PALE)
    # head resting on the left, blissfully asleep
    hx, hy = 332, 512
    p.poly([(hx - 84, hy - 62), (hx - 96, hy - 150), (hx - 22, hy - 104)],
           ORANGE)
    p.poly([(hx + 30, hy - 102), (hx + 92, hy - 148), (hx + 88, hy - 52)],
           ORANGE)
    p.poly([(hx - 74, hy - 76), (hx - 82, hy - 128), (hx - 36, hy - 96)],
           PINK)
    p.poly([(hx + 44, hy - 94), (hx + 80, hy - 126), (hx + 76, hy - 68)],
           PINK)
    p.circle(hx, hy, 116, ORANGE)
    p.ellipse(hx + 6, hy + 44, 76, 56, ORANGE_PALE)
    # forehead stripes
    for dx in (-38, 0, 38):
        p.line(hx + dx, hy - 108, hx + dx, hy - 74, 13, ORANGE_DARK)
    # closed happy eyes (downward arcs), tiny nose, content smile
    p.arc(hx - 46, hy - 6, 26, 15, 165, 11, INK)
    p.arc(hx + 48, hy - 6, 26, 15, 165, 11, INK)
    p.poly([(hx - 13, hy + 26), (hx + 15, hy + 26), (hx + 1, hy + 44)],
           PINK)
    p.arc(hx - 20, hy + 40, 22, 10, 150, 9, INK)
    p.arc(hx + 24, hy + 40, 22, 30, 170, 9, INK)
    # rosy cheeks and whiskers
    p.ellipse(hx - 78, hy + 34, 24, 15, PINK, alpha=0.65)
    p.ellipse(hx + 82, hy + 34, 24, 15, PINK, alpha=0.65)
    for side in (-1, 1):
        for i, dy in enumerate((-8, 10, 28)):
            p.line(hx + side * 66, hy + 26 + dy,
                   hx + side * 148, hy + 8 + dy * 2, 6, INK, alpha=0.7)
    # one paw draped over the rim, utterly relaxed
    p.curve(bezier((420, 668), (372, 748), (330, 796)), 56, ORANGE)
    p.ellipse(324, 806, 44, 36, ORANGE_PALE)
    for dx in (-22, 0, 22):
        p.line(324 + dx, 788, 324 + dx, 812, 7, ORANGE_DARK)
    # second paw tucked under the chin
    p.ellipse(430, 636, 52, 34, ORANGE_PALE, rot=0.4)
    for dx in (-18, 4):
        p.line(430 + dx, 620, 436 + dx, 644, 7, ORANGE_DARK)


def draw_dream(p):
    # dream bubbles rising from the cat: it is dreaming of a fish, not waking
    for bx, by, br in ((238, 356, 20), (196, 300, 30), (150, 226, 44)):
        p.circle(bx, by, br, WHITE, alpha=0.85)
        p.ring(bx, by, br, br - 5, BLUE, alpha=0.8)
    # little fish inside the biggest bubble
    fx, fy = 150, 226
    p.ellipse(fx, fy, 26, 15, TEAL)
    p.poly([(fx + 22, fy), (fx + 42, fy - 16), (fx + 42, fy + 16)], TEAL)
    p.circle(fx - 14, fy - 4, 4, INK)


def render():
    canvas = Canvas()
    p = Painter(canvas)
    draw_background(p)
    draw_clock(p)
    draw_cat(p)
    draw_dream(p)
    # box-downsample supersampled canvas to 1024x1024
    out = bytearray(1024 * 1024 * 3)
    src = canvas.px
    for y in range(1024):
        for x in range(1024):
            acc = [0, 0, 0]
            for dy in range(SS):
                base = ((y * SS + dy) * W + x * SS) * 3
                for dx in range(SS):
                    i = base + dx * 3
                    acc[0] += src[i]
                    acc[1] += src[i + 1]
                    acc[2] += src[i + 2]
            j = (y * 1024 + x) * 3
            n = SS * SS
            out[j] = acc[0] // n
            out[j + 1] = acc[1] // n
            out[j + 2] = acc[2] // n
    return bytes(out)


def write_png(path, rgb, width=1024, height=1024):
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                      8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    size = write_png(os.path.join(out_dir, "entry.png"), render())
    print("entry.png", size, "bytes")


if __name__ == "__main__":
    main()
