#!/usr/bin/env python3
"""ASTRAL AGE — pilot for an 80s New Age space magic fantasy series.

Renders a 60-second vertical video (720x1280, 24 fps, H.264 + AAC):
8 continuous shots of 7.5 s each. Every frame, every character and every
note of the ambient score is synthesised here by code — PIL + numpy for
the visuals, a numpy sine-pad synth for the audio. Nothing borrowed.

Lead character: Lyra, a hooded traveller, met in the opening shot and
back in the final shot. Story: she crosses a neon starfield, walks the
Star Road, wakes the Crystal Observatory, opens the Aurora Gate, kindles
the Sigil, reads the Star Chart, steps through the gate, and stands
beneath twin moons as the series title returns.

Run:  python3 make_video.py        (writes video.mp4 next to this file)
"""

import math
import os
import random
import struct
import subprocess
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 720, 1280          # output frame
BW, BH = 1440, 2560       # background canvas (2x, camera headroom)
FPS = 24
SHOT = 7.5                # seconds per shot
N_SHOTS = 8
DURATION = SHOT * N_SHOTS  # 60 s

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

INDIGO = (16, 8, 46)
VIOLET = (45, 27, 78)
MAGENTA = (255, 46, 136)
PINK = (255, 110, 199)
CYAN = (0, 229, 255)
ICE = (125, 249, 255)
GOLD = (255, 209, 102)
CREAM = (244, 228, 188)
WHITE = (255, 255, 255)


def font(size, bold=True):
    return ImageFont.truetype(FONT_BOLD if bold else FONT, size)


# ---------------------------------------------------------------- helpers

def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def nebula_bg(seed, mag=1.0, cyn=1.0, dark=INDIGO, n_stars=550):
    """Violet space with soft, billowy magenta/cyan nebula clouds,
    stars and vignette. Clouds come from very low-res noise fields so
    they read as airbrushed wisps, not static."""
    rng = np.random.default_rng(seed)

    def cloud(w, h, off):
        r2 = np.random.default_rng(seed + off)
        small = r2.random((h, w)).astype(np.float32)
        img = Image.fromarray((small * 255).astype(np.uint8)).resize(
            (BW, BH), Image.BICUBIC)
        return np.asarray(img, dtype=np.float32) / 255.0

    n1 = cloud(14, 24, 101)
    n2 = cloud(10, 18, 202)
    n3 = cloud(20, 36, 303)  # fine detail, kept faint
    base = np.zeros((BH, BW, 3), dtype=np.float32)
    base[:] = dark
    m = np.clip((n1 - 0.52) * 1.7, 0, 1) * mag
    c = np.clip((n2 - 0.52) * 1.7, 0, 1) * cyn
    f = np.clip((n3 - 0.55) * 1.5, 0, 1) * 0.35
    base[..., 0] += m * 120 + c * 10 + f * 60
    base[..., 1] += m * 30 + c * 110 + f * 40
    base[..., 2] += m * 90 + c * 160 + f * 110
    # gentle vertical gradient: deeper at top, faint violet glow low
    yy = np.linspace(0, 1, BH)[:, None]
    base *= (0.75 + 0.35 * yy)[..., None]
    # vignette
    yy2, xx = np.mgrid[0:BH, 0:BW]
    dx = (xx - BW / 2) / (BW / 2)
    dy = (yy2 - BH / 2) / (BH / 2)
    vig = np.clip(1.0 - 0.45 * (dx * dx + dy * dy), 0.35, 1.0)
    base *= vig[..., None]
    pic = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")
    pic = pic.filter(ImageFilter.GaussianBlur(28))
    d = ImageDraw.Draw(pic)
    r = random.Random(seed + 7)
    for _ in range(n_stars):
        x = r.uniform(0, BW)
        y = r.uniform(0, BH)
        b = r.uniform(0.35, 1.0)
        rad = r.choice([1, 1, 2, 2, 3])
        col = (int(255 * b), int(240 * b), int(255 * b))
        if r.random() < 0.12:  # sparkle star
            col = (int(255 * b), int(210 * b), int(150 * b))
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=col)
        if rad >= 3 and r.random() < 0.5:
            L = rad * 4
            d.line([x - L, y, x + L, y], fill=col, width=1)
            d.line([x, y - L, x, y + L], fill=col, width=1)
    return pic


def moon(pic, cx, cy, rad, color, glow_color):
    """Glowing disc with a soft halo, drawn onto an RGB image."""
    glow = Image.new("RGBA", pic.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([cx - rad * 2.2, cy - rad * 2.2, cx + rad * 2.2, cy + rad * 2.2],
               fill=glow_color + (70,))
    glow = glow.filter(ImageFilter.GaussianBlur(rad * 0.6))
    pic.paste(Image.alpha_composite(pic.convert("RGBA"), glow).convert("RGB"),
              (0, 0))
    d = ImageDraw.Draw(pic)
    d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=color)
    # limb shading: darker crescent on the lower right
    shade = Image.new("RGBA", pic.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    sd.ellipse([cx - rad * 0.55, cy - rad * 0.2, cx + rad * 1.05, cy + rad * 1.05],
               fill=(20, 10, 50, 90))
    shade = shade.filter(ImageFilter.GaussianBlur(rad * 0.35))
    pic.paste(Image.alpha_composite(pic.convert("RGBA"), shade).convert("RGB"),
              (0, 0))


def camera(bg, t, z0, z1, cx=0.5, cy=0.5, px=0.0, py=0.0):
    """Crop a slowly zooming/panning window out of the 2x background."""
    z = z0 + (z1 - z0) * t
    cw, ch = BW / z, BH / z
    x = cx * BW + px * t * BW - cw / 2
    y = cy * BH + py * t * BH - ch / 2
    x = min(max(x, 0), BW - cw)
    y = min(max(y, 0), BH - ch)
    return bg.crop((int(x), int(y), int(x + cw), int(y + ch))).resize((W, H),
                                                                     Image.LANCZOS)


def paste_sprite(frame, sprite, cx, cy, scale, flip=False):
    """Paste an RGBA sprite centred at (cx, cy) in frame coords."""
    w, h = sprite.size
    nw, nh = int(w * scale), int(h * scale)
    s = sprite.resize((nw, nh), Image.LANCZOS)
    if flip:
        s = s.transpose(Image.FLIP_LEFT_RIGHT)
    frame.paste(s, (int(cx - nw / 2), int(cy - nh / 2)), s)


def fit_size(text, size, spacing, max_w=660):
    """Shrink a font size until the letter-spaced text fits max_w."""
    while size > 18:
        f = font(size)
        total = sum(frame_text_w(f, ch) for ch in text) + spacing * (len(text) - 1)
        if total <= max_w:
            return size
        size -= 2
    return size


def glow_text(frame, text, y, size, fill, glow, spacing=6, alpha=255):
    """Letter-spaced text with a soft coloured halo; auto-fits width."""
    size = fit_size(text, size, spacing)
    f = font(size)
    widths = [frame_text_w(f, ch) for ch in text]
    total = sum(widths) + spacing * (len(text) - 1)
    glow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(glow_layer)
    x = (W - total) // 2
    for ch, wch in zip(text, widths):
        d.text((x, y), ch, font=f, fill=glow + (alpha,))
        x += wch + spacing
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(8))
    main_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d2 = ImageDraw.Draw(main_layer)
    x = (W - total) // 2
    for ch, wch in zip(text, widths):
        d2.text((x, y), ch, font=f, fill=fill + (alpha,))
        x += wch + spacing
    merged = Image.alpha_composite(frame.convert("RGBA"), glow_layer)
    merged = Image.alpha_composite(merged, main_layer)
    frame.paste(merged.convert("RGB"), (0, 0))


def frame_text_w(f, ch):
    return f.getbbox(ch)[2] - f.getbbox(ch)[0]


def caption(frame, text, t, y=1160):
    """Small series caption fading in and out across a shot."""
    a = 0.0
    if t < 0.12:
        a = t / 0.12
    elif t > 0.82:
        a = max(0.0, (1.0 - t) / 0.18)
    else:
        a = 1.0
    if a <= 0:
        return
    size = fit_size(text, 30, 5)
    f = font(size)
    tw = sum(frame_text_w(f, ch) for ch in text) + 5 * (len(text) - 1)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text(((W - tw) // 2, y), text, font=f,
           fill=(232, 220, 255, int(255 * a)))
    frame.paste(Image.alpha_composite(frame.convert("RGBA"), layer).convert("RGB"),
                (0, 0))


def sparkles(frame, frame_no, n=45, seed=0):
    """Deterministic twinkling dust motes, seeded per frame."""
    r = random.Random(frame_no * 131 + seed)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x = r.uniform(0, W)
        y = r.uniform(0, H)
        a = int(r.uniform(40, 200) * (0.5 + 0.5 * math.sin(frame_no * 0.3 + x)))
        rad = r.choice([1, 1, 2])
        col = r.choice([MAGENTA, CYAN, GOLD, WHITE])
        d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=col + (max(a, 0),))
    frame.paste(Image.alpha_composite(frame.convert("RGBA"), layer).convert("RGB"),
                (0, 0))


# ---------------------------------------------------------------- Lyra

def lyra_sprite(back_view=False):
    """Hooded traveller Lyra, RGBA, 600x1200. Drawn once, reused."""
    S = Image.new("RGBA", (600, 1200), (0, 0, 0, 0))
    d = ImageDraw.Draw(S)
    # aura
    aura = Image.new("RGBA", (600, 1200), (0, 0, 0, 0))
    ad = ImageDraw.Draw(aura)
    ad.ellipse([110, 60, 490, 1180], fill=(120, 40, 220, 60))
    aura = aura.filter(ImageFilter.GaussianBlur(60))
    S = Image.alpha_composite(S, aura)
    d = ImageDraw.Draw(S)
    # staff (right side)
    d.line([468, 260, 468, 1140], fill=(150, 115, 60, 255), width=12)
    orb = Image.new("RGBA", (600, 1200), (0, 0, 0, 0))
    od = ImageDraw.Draw(orb)
    od.ellipse([418, 160, 518, 260], fill=(255, 209, 102, 90))
    orb = orb.filter(ImageFilter.GaussianBlur(18))
    S = Image.alpha_composite(S, orb)
    d = ImageDraw.Draw(S)
    d.ellipse([438, 180, 498, 240], fill=GOLD + (255,))
    d.ellipse([452, 194, 484, 226], fill=(255, 245, 200, 255))
    # cloak: magenta rim copy shifted right, then violet body
    d.polygon([(168, 330), (432, 330), (500, 1150), (100, 1150)],
              fill=(255, 46, 136, 255))
    d.polygon([(160, 330), (424, 330), (488, 1150), (96, 1150)],
              fill=(38, 17, 80, 255))
    # cloak folds
    for fx in (210, 300, 390):
        d.line([fx, 380, fx - 18, 1120], fill=(58, 28, 110, 255), width=7)
    # gold hem trim
    d.line([100, 1140, 492, 1140], fill=GOLD + (255,), width=6)
    # hood
    d.ellipse([185, 60, 415, 300], fill=(26, 11, 51, 255))
    d.ellipse([215, 110, 385, 290], fill=(10, 5, 24, 255))
    if not back_view:
        # glowing cyan eyes
        eyes = Image.new("RGBA", (600, 1200), (0, 0, 0, 0))
        ed = ImageDraw.Draw(eyes)
        ed.ellipse([248, 196, 276, 210], fill=CYAN + (255,))
        ed.ellipse([324, 196, 352, 210], fill=CYAN + (255,))
        eyes = eyes.filter(ImageFilter.GaussianBlur(3))
        S = Image.alpha_composite(S, eyes)
        d = ImageDraw.Draw(S)
        d.ellipse([250, 197, 274, 209], fill=(220, 255, 255, 255))
        d.ellipse([326, 197, 350, 209], fill=(220, 255, 255, 255))
    # gold clasp
    d.ellipse([286, 322, 314, 350], fill=GOLD + (255,))
    return S


def sigil_layer(size=520):
    """Golden eight-point star sigil on transparency."""
    L = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(L)
    c = size // 2
    R = size // 2 - 20
    for k in range(8):
        ang = math.pi * k / 4
        x2 = c + R * math.cos(ang)
        y2 = c + R * math.sin(ang)
        d.line([c, c, x2, y2], fill=GOLD + (255,), width=10)
    d.ellipse([c - R, c - R, c + R, c + R], outline=GOLD + (255,), width=8)
    d.ellipse([c - R * 0.55, c - R * 0.55, c + R * 0.55, c + R * 0.55],
              outline=(255, 240, 180, 255), width=5)
    # inner star polygon
    pts = []
    for k in range(16):
        ang = math.pi * k / 8
        rr = R * 0.55 if k % 2 else R * 0.85
        pts.append((c + rr * math.cos(ang), c + rr * math.sin(ang)))
    d.polygon(pts, outline=(255, 220, 140, 255))
    d.ellipse([c - 16, c - 16, c + 16, c + 16], fill=(255, 245, 200, 255))
    return L


def ring_layer(size=1100):
    """Aurora gate: concentric magenta/cyan arcs on transparency."""
    L = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(L)
    c = size // 2
    for r, col, wd in ((470, MAGENTA, 26), (420, CYAN, 18), (360, PINK, 12),
                       (300, ICE, 8)):
        d.ellipse([c - r, c - r, c + r, c + r], outline=col + (220,), width=wd)
    # dashed bright arc segments
    for r, col, wd, a0, a1 in ((470, WHITE, 10, 20, 140),
                               (420, WHITE, 8, 200, 300),
                               (360, GOLD, 8, 300, 40)):
        d.arc([c - r, c - r, c + r, c + r], a0, a1, fill=col + (255,), width=wd)
    return L


# ---------------------------------------------------------------- shots

LYRA = lyra_sprite()
LYRA_BACK = lyra_sprite(back_view=True)
SIGIL = sigil_layer()
RING = ring_layer()

BG1 = nebula_bg(11, mag=1.1, cyn=0.7)
moon(BG1, 1150, 330, 120, (255, 240, 200), (255, 200, 120))
BG2 = nebula_bg(23, mag=1.2, cyn=0.9)
BG3 = nebula_bg(37, mag=0.7, cyn=1.1)
BG4 = nebula_bg(41, mag=1.3, cyn=1.0)
BG5 = nebula_bg(53, mag=0.9, cyn=0.8)
BG6 = nebula_bg(67, mag=0.8, cyn=1.2)
BG7 = nebula_bg(71, mag=1.3, cyn=1.0)
BG8 = nebula_bg(83, mag=1.0, cyn=0.8)
moon(BG8, 330, 380, 130, (255, 236, 190), (255, 200, 120))
moon(BG8, 1080, 260, 80, (190, 245, 255), (120, 220, 255))

# crystal observatory baked into BG3
_cr = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
_cd = ImageDraw.Draw(_cr)
_cx, _cy = 720, 1250
_cr_pts = [(720, 420), (1020, 900), (880, 1500), (560, 1500), (420, 900)]
_cd.polygon(_cr_pts, fill=(0, 229, 255, 70))
_cd.polygon([(720, 420), (1020, 900), (720, 1250)], fill=(255, 110, 199, 150))
_cd.polygon([(720, 420), (420, 900), (720, 1250)], fill=(125, 249, 255, 175))
_cd.polygon([(720, 1250), (1020, 900), (880, 1500), (560, 1500), (420, 900)],
            outline=(255, 255, 255, 160))
_cr = _cr.filter(ImageFilter.GaussianBlur(2))
BG3 = Image.alpha_composite(BG3.convert("RGBA"), _cr).convert("RGB")
# chrome hill baked into BG8 (bottom silhouette)
_hill = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
_hd = ImageDraw.Draw(_hill)
_hd.polygon([(0, 2560), (0, 2180), (500, 2050), (1000, 2200), (1440, 2080),
             (1440, 2560)], fill=(24, 12, 52, 255))
_hd.line([(0, 2180), (500, 2050), (1000, 2200), (1440, 2080)],
         fill=(255, 209, 102, 255), width=8)
BG8 = Image.alpha_composite(BG8.convert("RGBA"), _hill).convert("RGB")
# star-road path baked into BG2: diagonal glowing band
_road = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
_rd = ImageDraw.Draw(_road)
_rd.polygon([(0, 2560), (560, 1750), (880, 1750), (1440, 2560)],
            fill=(255, 110, 199, 60))
_rd.polygon([(240, 2560), (620, 1750), (820, 1750), (1200, 2560)],
            fill=(255, 209, 102, 90))
_rd.line([(620, 1750), (240, 2560)], fill=(255, 240, 200, 255), width=10)
_rd.line([(820, 1750), (1200, 2560)], fill=(255, 240, 200, 255), width=10)
_road = _road.filter(ImageFilter.GaussianBlur(6))
BG2 = Image.alpha_composite(BG2.convert("RGBA"), _road).convert("RGB")
# constellation chart baked into BG6: gold lines between bright stars
_chart = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
_cd2 = ImageDraw.Draw(_chart)
_pts = [(300, 500), (620, 380), (980, 560), (1150, 900), (760, 1050),
        (420, 900), (300, 500)]
for a, b in zip(_pts, _pts[1:]):
    _cd2.line([a, b], fill=(255, 209, 102, 220), width=6)
for (x, y) in _pts[:-1]:
    _cd2.ellipse([x - 18, y - 18, x + 18, y + 18], fill=(255, 245, 200, 255))
    _cd2.ellipse([x - 34, y - 34, x + 34, y + 34], outline=(255, 209, 102, 180),
                 width=4)
_chart = _chart.filter(ImageFilter.GaussianBlur(1))
BG6 = Image.alpha_composite(BG6.convert("RGBA"), _chart).convert("RGB")


def shot1(t, fno):
    fr = camera(BG1, t, 1.00, 1.08, cy=0.52)
    paste_sprite(fr, LYRA, 360, 700, 0.62)
    sparkles(fr, fno, 40, seed=1)
    a = min(1.0, max(0.0, (t - 0.12) / 0.25))
    if a > 0:
        glow_text(fr, "ASTRAL AGE", 1080, 96, GOLD, MAGENTA, spacing=10,
                  alpha=int(255 * a))
    a2 = min(1.0, max(0.0, (t - 0.30) / 0.25))
    if a2 > 0:
        glow_text(fr, "A PILOT IN STAR MAGIC", 1190, 34, CREAM, CYAN, spacing=5,
                  alpha=int(255 * a2))
    return fr


def shot2(t, fno):
    fr = camera(BG2, t, 1.00, 1.06, cx=0.5, cy=0.55, px=0.06)
    bob = math.sin(t * math.pi * 4) * 8
    paste_sprite(fr, LYRA, 360 + t * 60 - 30, 950 + bob, 0.34)
    # shooting star
    if 0.35 < t < 0.65:
        p = (t - 0.35) / 0.3
        x0, y0 = 120 + p * 480, 180 + p * 260
        d = ImageDraw.Draw(fr)
        d.line([x0, y0, x0 - 140, y0 - 70], fill=WHITE, width=4)
        d.ellipse([x0 - 6, y0 - 6, x0 + 6, y0 + 6], fill=WHITE)
    sparkles(fr, fno, 35, seed=2)
    caption(fr, "THE STAR ROAD", t)
    return fr


def shot3(t, fno):
    fr = camera(BG3, t, 1.08, 1.00, cy=0.5)
    paste_sprite(fr, LYRA, 360, 1060, 0.30)
    sparkles(fr, fno, 40, seed=3)
    caption(fr, "THE CRYSTAL OBSERVATORY", t)
    return fr


def shot4(t, fno):
    fr = camera(BG4, t, 1.00, 1.07, cy=0.48)
    ring = RING.rotate(t * 24, resample=Image.BICUBIC, center=(550, 550))
    paste_sprite(fr, ring, 360, 560, 0.85)
    paste_sprite(fr, LYRA, 360, 1010, 0.36)
    sparkles(fr, fno, 50, seed=4)
    caption(fr, "THE AURORA GATE", t)
    return fr


def shot5(t, fno):
    fr = camera(BG5, t, 1.00, 1.12, cy=0.5)
    paste_sprite(fr, LYRA, 360, 720, 0.58)
    pulse = 1.0 + 0.07 * math.sin(t * math.pi * 3)
    sig = SIGIL.rotate(-t * 30, resample=Image.BICUBIC, center=(260, 260))
    paste_sprite(fr, sig, 360, 330, 0.55 * pulse)
    sparkles(fr, fno, 55, seed=5)
    caption(fr, "THE SIGIL", t)
    return fr


def shot6(t, fno):
    fr = camera(BG6, t, 1.00, 1.05, cy=0.45, py=0.06)
    paste_sprite(fr, LYRA_BACK, 360, 1000, 0.34)
    sparkles(fr, fno, 45, seed=6)
    caption(fr, "THE STAR CHART", t)
    return fr


def shot7(t, fno):
    fr = camera(BG7, t, 1.00, 1.10, cy=0.48)
    ring = RING.rotate(t * 18, resample=Image.BICUBIC, center=(550, 550))
    paste_sprite(fr, ring, 360, 560, 0.9)
    paste_sprite(fr, LYRA, 360, 990 - t * 120, 0.36 - t * 0.06)
    # light burst growing into the gate
    burst = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(burst)
    r = int(60 + t * t * 700)
    bd.ellipse([360 - r, 560 - r, 360 + r, 560 + r],
               fill=(255, 240, 200, int(200 * t)))
    burst = burst.filter(ImageFilter.GaussianBlur(40))
    fr.paste(Image.alpha_composite(fr.convert("RGBA"), burst).convert("RGB"),
             (0, 0))
    sparkles(fr, fno, 50, seed=7)
    caption(fr, "THROUGH THE GATE", t)
    return fr


def shot8(t, fno):
    fr = camera(BG8, t, 1.07, 1.00, cy=0.5)
    paste_sprite(fr, LYRA_BACK, 360, 980, 0.48)
    sparkles(fr, fno, 45, seed=8)
    a = min(1.0, max(0.0, (t - 0.15) / 0.25))
    if a > 0:
        glow_text(fr, "ASTRAL AGE", 240, 88, GOLD, MAGENTA, spacing=10,
                  alpha=int(255 * a))
    a2 = min(1.0, max(0.0, (t - 0.30) / 0.25))
    if a2 > 0:
        glow_text(fr, "EPISODE ONE · THE STAR ROAD", 340, 32, CREAM, CYAN,
                  spacing=4, alpha=int(255 * a2))
    return fr


SHOTS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, shot8]


# ---------------------------------------------------------------- audio

def make_audio(path):
    """60 s of original ambient New Age pad: detuned sine chords with
    slow swells, a low drone and sparse pentatonic sparkle notes."""
    sr = 44100
    n = int(DURATION * sr)
    t = np.arange(n) / sr
    # chord roots (Hz) changing every 15 s: Am, F, C, G
    chords = [
        [110.00, 130.81, 164.81, 196.00, 246.94],
        [87.31, 130.81, 174.61, 220.00, 261.63],
        [130.81, 164.81, 196.00, 246.94, 329.63],
        [98.00, 146.83, 196.00, 246.94, 293.66],
    ]
    sig = np.zeros(n, dtype=np.float64)
    for ci, notes in enumerate(chords):
        s0 = int(ci * 15 * sr)
        s1 = int(min(n, (ci + 1) * 15 * sr + 2 * sr))
        seg = t[s0:s1] - t[s0]
        for f0 in notes:
            swell = 0.5 + 0.5 * np.sin(2 * np.pi * 0.05 * seg + f0 * 0.01)
            sig[s0:s1] += 0.055 * swell * np.sin(2 * np.pi * f0 * seg)
            sig[s0:s1] += 0.035 * swell * np.sin(2 * np.pi * f0 * 1.005 * seg)
    # low drone
    sig += 0.06 * np.sin(2 * np.pi * 55.0 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.03 * t))
    # high shimmer
    sig += 0.012 * np.sin(2 * np.pi * 880.0 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.08 * t))
    # sparse sparkle arpeggio (pentatonic)
    rng = np.random.default_rng(99)
    penta = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]
    for k in range(48):
        st = rng.uniform(1.0, DURATION - 2.0)
        f0 = rng.choice(penta)
        i0 = int(st * sr)
        L = int(1.6 * sr)
        env = np.exp(-np.arange(L) / (sr * 0.45))
        sig[i0:i0 + L] += 0.05 * env * np.sin(2 * np.pi * f0 * np.arange(L) / sr)
    # fades
    fi = int(2 * sr)
    sig[:fi] *= np.linspace(0, 1, fi)
    fo = int(4 * sr)
    sig[-fo:] *= np.linspace(1, 0, fo)
    sig = np.clip(sig / np.max(np.abs(sig)) * 0.85, -1, 1)
    stereo = np.stack([sig, sig], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


# ---------------------------------------------------------------- main

def main():
    work = os.path.join(HERE, "..", "work")
    os.makedirs(work, exist_ok=True)
    audio = make_audio(os.path.join(work, "audio.wav"))
    out = os.path.join(HERE, "video.mp4")
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-",
        "-i", audio,
        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", "-movflags", "+faststart", out,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total = N_SHOTS * int(SHOT * FPS)
    for fno in range(total):
        si = min(fno // int(SHOT * FPS), N_SHOTS - 1)
        t = (fno % int(SHOT * FPS)) / int(SHOT * FPS)
        frame = SHOTS[si](t, fno)
        try:
            proc.stdin.write(frame.tobytes())
        except BrokenPipeError:
            break
        if fno % 240 == 0:
            print(f"frame {fno}/{total}", flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit(f"ffmpeg failed with code {proc.returncode}")
    print("wrote", out)


if __name__ == "__main__":
    main()
