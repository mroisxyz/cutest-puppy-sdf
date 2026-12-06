"""Draw a cute puppy with pure Python and write it as a PNG.

The picture is rasterised from signed distance fields (soft ellipses,
rounded boxes, capsules and polygons), shaded with simple vertical
gradients, and encoded as a PNG with zlib alone - no third-party
libraries are imported, so it runs on a bare Python 3.13.
"""

import math
import os
import struct
import zlib

W = H = 1024
OUT_DIR = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")

# ---------------------------------------------------------------- colour ---


def hex_rgb(s):
    s = s.lstrip("#")
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


def mix(a, b, t):
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t)


def smoothstep(e0, e1, x):
    t = (x - e0) / (e1 - e0)
    if t < 0.0:
        return 0.0
    if t > 1.0:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


# ---------------------------------------------------------------- shapes ---
# Every primitive returns (sdf, bbox) where sdf(x, y) < 0 means inside.


def ellipse(cx, cy, rx, ry, rot=0.0):
    c, s = math.cos(rot), math.sin(rot)

    def f(x, y):
        dx, dy = x - cx, y - cy
        u = (dx * c + dy * s) / rx
        v = (-dx * s + dy * c) / ry
        k = math.sqrt(u * u + v * v)
        return (k - 1.0) * min(rx, ry)

    r = max(rx, ry) + 2
    return f, (cx - r, cy - r, cx + r, cy + r)


def round_box(cx, cy, hw, hh, r, rot=0.0):
    c, s = math.cos(rot), math.sin(rot)

    def f(x, y):
        dx, dy = x - cx, y - cy
        u = abs(dx * c + dy * s) - hw + r
        v = abs(-dx * s + dy * c) - hh + r
        qu = max(u, 0.0)
        qv = max(v, 0.0)
        return math.hypot(qu, qv) + min(max(u, v), 0.0) - r

    r2 = math.hypot(hw, hh) + 2
    return f, (cx - r2, cy - r2, cx + r2, cy + r2)


def capsule(x1, y1, x2, y2, rad):
    def f(x, y):
        px, py = x - x1, y - y1
        bx, by = x2 - x1, y2 - y1
        den = bx * bx + by * by
        h = 0.0 if den == 0 else (px * bx + py * by) / den
        h = 0.0 if h < 0.0 else (1.0 if h > 1.0 else h)
        return math.hypot(px - bx * h, py - by * h) - rad

    r = rad + 2
    return f, (min(x1, x2) - r, min(y1, y2) - r, max(x1, x2) + r, max(y1, y2) + r)


def poly(points):
    n = len(points)
    edges = []
    for i in range(n):
        (ax, ay), (bx, by) = points[i], points[(i + 1) % n]
        edges.append((ax, ay, bx, by))

    def f(x, y):
        d = (x - points[0][0]) ** 2 + (y - points[0][1]) ** 2
        sign = 1.0
        for ax, ay, bx, by in edges:
            ex, ey = bx - ax, by - ay
            wx, wy = x - ax, y - ay
            den = ex * ex + ey * ey
            t = 0.0 if den == 0 else (wx * ex + wy * ey) / den
            t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
            qx, qy = wx - ex * t, wy - ey * t
            d = min(d, qx * qx + qy * qy)
            c1 = y >= ay
            c2 = y < by
            c3 = ex * wy > ey * wx
            if (c1 and c2 and c3) or (not c1 and not c2 and not c3):
                sign = -sign
        return sign * math.sqrt(d)

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return f, (min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2)


def heart(cx, cy, s):
    """Two lobes and a triangle, blended into one soft shape."""
    f1, b1 = ellipse(cx - s * 0.5, cy - s * 0.25, s * 0.62, s * 0.62)
    f2, b2 = ellipse(cx + s * 0.5, cy - s * 0.25, s * 0.62, s * 0.62)
    f3, b3 = poly([(cx - s * 1.02, cy - s * 0.12), (cx + s * 1.02, cy - s * 0.12), (cx, cy + s * 1.05)])

    def f(x, y):
        return min(f1(x, y), f2(x, y), f3(x, y))

    return f, (min(b1[0], b2[0], b3[0]), min(b1[1], b2[1], b3[1]),
               max(b1[2], b2[2], b3[2]), max(b1[3], b2[3], b3[3]))


def stroke(pts, rad):
    segs = [capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], rad) for i in range(len(pts) - 1)]

    def f(x, y):
        return min(s[0](x, y) for s in segs)

    return f, (min(s[1][0] for s in segs), min(s[1][1] for s in segs),
               max(s[1][2] for s in segs), max(s[1][3] for s in segs))


# --------------------------------------------------------------- canvas ----


class Canvas:
    def __init__(self):
        self.px = [0.0] * (W * H * 3)

    def set_px(self, x, y, c):
        i = (y * W + x) * 3
        self.px[i] = c[0]
        self.px[i + 1] = c[1]
        self.px[i + 2] = c[2]

    def get_px(self, x, y):
        i = (y * W + x) * 3
        return self.px[i], self.px[i + 1], self.px[i + 2]

    def background(self):
        top = hex_rgb("#EAF7FF")
        bottom = hex_rgb("#BFE0FA")
        glow = hex_rgb("#FFF3D6")
        for y in range(H):
            base = mix(top, bottom, y / (H - 1))
            for x in range(W):
                dx, dy = (x - W * 0.5) / W, (y - H * 0.55) / H
                g = math.exp(-(dx * dx + dy * dy) * 8.0) * 0.7
                self.set_px(x, y, mix(base, glow, g))

    def fill(self, shape, color, alpha=1.0, color2=None, y0=None, y1=None,
             clip=None, feather=1.2):
        sdf, (x0, y0b, x1, y1b) = shape
        if color2 is None:
            color2 = color
        if y0 is None:
            y0, y1 = y0b, y1b
        xa = max(0, int(math.floor(x0)))
        xb = min(W - 1, int(math.ceil(x1)))
        ya = max(0, int(math.floor(y0b)))
        yb = min(H - 1, int(math.ceil(y1b)))
        for y in range(ya, yb + 1):
            for x in range(xa, xb + 1):
                d = sdf(x + 0.5, y + 0.5)
                cov = 1.0 - smoothstep(-feather, feather, d)
                if cov <= 0.0:
                    continue
                if clip is not None:
                    cov *= 1.0 - smoothstep(-feather, feather, clip(x + 0.5, y + 0.5))
                    if cov <= 0.0:
                        continue
                a = cov * alpha
                t = (y - y0) / (y1 - y0) if y1 > y0 else 0.0
                c = mix(color, color2, t)
                old = self.get_px(x, y)
                self.set_px(x, y, mix(old, c, a))

    def to_rgb_bytes(self):
        out = bytearray(W * H * 3)
        for i, v in enumerate(self.px):
            out[i] = 0 if v <= 0.0 else (255 if v >= 1.0 else int(v * 255.0 + 0.5))
        return bytes(out)


# ------------------------------------------------------------ the puppy ----


def draw():
    cv = Canvas()
    cv.background()

    cream = hex_rgb("#FFF3E0")
    cream_dark = hex_rgb("#EFD3AF")
    caramel = hex_rgb("#C98A57")
    caramel_dark = hex_rgb("#A5642F")
    brown = hex_rgb("#7A4A28")
    ink = hex_rgb("#2A1E1A")
    pink = hex_rgb("#FF9FB0")
    white = (1.0, 1.0, 1.0)

    # floating hearts
    for hx, hy, hs, ha in [(178, 200, 22, 0.30), (846, 178, 28, 0.26), (136, 690, 16, 0.20),
                          (884, 626, 20, 0.22), (246, 882, 15, 0.18), (788, 866, 18, 0.20)]:
        cv.fill(heart(hx, hy, hs), pink, alpha=ha)

    # soft ground shadow
    cv.fill(ellipse(512, 806, 262, 52), brown, alpha=0.14, feather=30)

    # ears, behind the head
    for side in (-1, 1):
        ex = 512 + side * 246
        cv.fill(ellipse(ex, 492, 104, 190, rot=side * 0.42), caramel,
                color2=caramel_dark, y0=310, y1=690, feather=1.6)
        cv.fill(ellipse(ex - side * 6, 512, 58, 132, rot=side * 0.42), hex_rgb("#8E552B"),
                alpha=0.55, feather=10)

    # head
    head, hb = ellipse(512, 470, 250, 234)
    cv.fill((head, hb), cream, color2=cream_dark, y0=250, y1=720, feather=1.6)
    cv.fill(ellipse(430, 330, 150, 92, rot=-0.3), white, alpha=0.30, clip=head, feather=40)

    # caramel patch around the left eye, clipped to the head
    patch, pb = ellipse(398, 408, 142, 118, rot=-0.4)
    cv.fill((patch, pb), caramel, color2=caramel_dark, y0=300, y1=540, clip=head, feather=7)

    # muzzle
    cv.fill(ellipse(512, 566, 142, 104), hex_rgb("#FFFAF1"), color2=hex_rgb("#F7E8D2"),
            y0=462, y1=674, feather=1.6)

    # blush
    cv.fill(ellipse(330, 566, 50, 26), pink, alpha=0.42, feather=9)
    cv.fill(ellipse(700, 566, 50, 26), pink, alpha=0.42, feather=9)

    # eyes
    for side in (-1, 1):
        ex = 512 + side * 84
        cv.fill(ellipse(ex, 430, 62, 74), ink, color2=hex_rgb("#43291A"), y0=358, y1=506, feather=1.4)
        cv.fill(ellipse(ex - 19, 404, 20, 23), white, alpha=0.95, feather=3)
        cv.fill(ellipse(ex + 17, 454, 9, 10), white, alpha=0.55, feather=2)

    # brows
    for side in (-1, 1):
        bx = 512 + side * 84
        cv.fill(stroke([(bx - 24, 340), (bx, 331), (bx + 24, 340)], 5), brown, alpha=0.5, feather=2)

    # nose
    cv.fill(ellipse(512, 540, 38, 27), ink, color2=hex_rgb("#4A342C"), y0=514, y1=568, feather=1.4)
    cv.fill(ellipse(500, 530, 12, 7), white, alpha=0.7, feather=2)

    # mouth
    cv.fill(stroke([(512, 566), (484, 592), (512, 598)], 4.5), ink, alpha=0.85, feather=1.4)
    cv.fill(stroke([(512, 598), (540, 592), (512, 566)], 4.5), ink, alpha=0.85, feather=1.4)
    cv.fill(ellipse(512, 614, 24, 17), pink, color2=hex_rgb("#FF7E93"), y0=598, y1=632, feather=1.4)
    cv.fill(stroke([(512, 602), (512, 626)], 2), hex_rgb("#E8657E"), alpha=0.7, feather=1.2)

    # paws
    for side in (-1, 1):
        px = 512 + side * 112
        cv.fill(round_box(px, 726, 74, 58, 44), cream, color2=cream_dark, y0=670, y1=786, feather=1.6)
        for k in (-1, 0, 1):
            cv.fill(stroke([(px + k * 24, 758), (px + k * 24, 776)], 3.5), cream_dark, alpha=0.8, feather=1.4)

    return cv


def write_png(path, rgb):
    raw = b"".join(b"\x00" + rgb[y * W * 3:(y + 1) * W * 3] for y in range(H))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    cv = draw()
    write_png(os.path.join(OUT_DIR, "entry.png"), cv.to_rgb_bytes())


if __name__ == "__main__":
    main()
