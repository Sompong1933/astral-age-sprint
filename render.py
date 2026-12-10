#!/usr/bin/env python3
"""Astral Age Sprint — procedural renderer for a 60s vertical 80s New Age
space-magic fantasy pilot. Original visuals + original synth audio, made
entirely with numpy / PIL / ffmpeg on this machine.

8 shots x 7.5s @ 10 fps, 720x1280 frames, upscaled to 1080x1920 on encode.
A hooded traveller (deep indigo robe, gold trim, glowing staff) opens shot 1
and returns in shot 8.
"""
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 720, 1280
FPS = 10
DUR = 60
NFRAMES = FPS * DUR
SHOTS = 8
SHOT_LEN = NFRAMES // SHOTS  # 75 frames = 7.5 s

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
VIDEO = os.path.join(OUT_DIR, "video.mp4")
AUDIO_WAV = os.path.join(OUT_DIR, "audio.wav")
PREVIEW_DIR = os.path.join(OUT_DIR, "preview")

FONT_TITLE = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
FONT_SUB = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

ROBE = (58, 38, 128)        # deep indigo robe — same in shot 1 and shot 8
ROBE_DARK = (28, 16, 66)
GOLD = (255, 205, 110)
CYAN = (120, 230, 255)
MAGENTA = (255, 110, 200)


# ---------------------------------------------------------------- backgrounds
def _gauss_blob(shape, cx, cy, sx, sy, amp):
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float32)
    g = np.exp(-(((xx - cx) / sx) ** 2 + ((yy - cy) / sy) ** 2))
    return g * amp


def make_nebula(seed, palette):
    rng = np.random.default_rng(seed)
    base = np.zeros((H, W, 3), dtype=np.float32)
    # vertical sky gradient: near-black top to deep violet bottom
    grad = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None, None]
    top = np.array([6, 4, 18], dtype=np.float32)
    bot = np.array([26, 10, 52], dtype=np.float32)
    base += top[None, None, :] * (1 - grad) + bot[None, None, :] * grad
    for _ in range(26):
        cx = rng.uniform(-80, W + 80)
        cy = rng.uniform(-80, H + 80)
        sx = rng.uniform(90, 320)
        sy = rng.uniform(70, 260)
        col = np.array(palette[rng.integers(len(palette))], dtype=np.float32)
        amp = rng.uniform(0.10, 0.34)
        blob = _gauss_blob((H, W), cx, cy, sx, sy, amp)
        base += blob[:, :, None] * col[None, None, :]
    return np.clip(base, 0, 255)


def make_stars(seed, n=420):
    rng = np.random.default_rng(seed)
    xs = rng.integers(0, W, n)
    ys = rng.integers(0, H, n)
    br = rng.uniform(0.35, 1.0, n)
    sp = rng.uniform(0.4, 2.4, n)
    ph = rng.uniform(0, 2 * math.pi, n)
    sz = rng.choice([1, 1, 1, 2], n)
    return xs, ys, br, sp, ph, sz


def apply_stars(img, stars, t):
    xs, ys, br, sp, ph, sz = stars
    tw = 0.55 + 0.45 * np.sin(t * sp + ph)
    val = np.clip(br * tw, 0, 1)
    for x, y, v, s in zip(xs, ys, val, sz):
        b = int(200 * v) + 55
        img[y:y + s, x:x + s, :] = np.maximum(
            img[y:y + s, x:x + s, :], b)
    return img


def vignette(img):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = (xx - W / 2) / (W / 2)
    dy = (yy - H / 2) / (H / 2)
    d = np.sqrt(dx ** 2 + dy ** 2)
    vig = np.clip(1.0 - 0.28 * np.maximum(d - 0.55, 0) ** 2, 0.55, 1.0)
    return img * vig[:, :, None]


# ------------------------------------------------------------------- helpers
def to_pil(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def glow_layer(size, draw_fn, blur=18):
    layer = Image.new("RGB", size, (0, 0, 0))
    d = ImageDraw.Draw(layer)
    draw_fn(d)
    return layer.filter(ImageFilter.GaussianBlur(blur))


def add_glow(img_pil, draw_fn, blur=18, strength=1.0):
    glow = glow_layer(img_pil.size, draw_fn, blur)
    arr = np.asarray(img_pil).astype(np.float32)
    g = np.asarray(glow).astype(np.float32) * strength
    return to_pil(np.clip(arr + g, 0, 255))


def draw_planet(d, cx, cy, r, body=(235, 190, 150), band=(200, 120, 110),
                ring_col=(255, 220, 170)):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=body)
    for k, col in enumerate([(210, 150, 130), (190, 110, 120), (225, 175, 140)]):
        y0 = cy - r + (k + 1) * (2 * r) / 4 - r * 0.12
        d.ellipse([cx - r, y0, cx + r, y0 + r * 0.22], fill=col)
    # ring: two arcs
    d.ellipse([cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42],
              outline=ring_col, width=7)
    d.ellipse([cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42],
              outline=(255, 240, 210), width=2)


def draw_traveller(d, x, y, s, bob=0.0, staff_up=True, robe=ROBE):
    """Hooded traveller silhouette, feet at (x, y), scale s (height ~ 260*s)."""
    y += bob
    h = 260 * s
    w = 92 * s
    # robe: trapezoid flaring to the ground
    d.polygon([(x - w * 0.32, y - h * 0.62), (x + w * 0.32, y - h * 0.62),
               (x + w * 0.62, y), (x - w * 0.62, y)], fill=robe)
    # robe fold lines
    d.line([(x - w * 0.10, y - h * 0.60), (x - w * 0.22, y - h * 0.05)],
           fill=ROBE_DARK, width=max(1, int(3 * s)))
    d.line([(x + w * 0.12, y - h * 0.60), (x + w * 0.26, y - h * 0.05)],
           fill=ROBE_DARK, width=max(1, int(3 * s)))
    # gold hem
    d.line([(x - w * 0.60, y - 2), (x + w * 0.60, y - 2)], fill=GOLD,
           width=max(1, int(4 * s)))
    # shoulders / hood
    d.ellipse([x - w * 0.42, y - h * 0.86, x + w * 0.42, y - h * 0.55],
              fill=robe)
    d.ellipse([x - w * 0.26, y - h * 1.0, x + w * 0.26, y - h * 0.72],
              fill=ROBE_DARK)
    # face shadow with faint gold glow
    d.ellipse([x - w * 0.13, y - h * 0.94, x + w * 0.13, y - h * 0.78],
              fill=(8, 4, 20))
    # staff
    sx = x + w * 0.55
    top = y - h * (1.12 if staff_up else 0.95)
    d.line([(sx, y - h * 0.05), (sx, top)], fill=(90, 60, 30),
           width=max(2, int(5 * s)))
    return (sx, top)


def draw_staff_orb(img_pil, x, y, r, col=GOLD):
    img_pil = add_glow(img_pil,
                       lambda d: d.ellipse([x - r, y - r, x + r, y + r],
                                           fill=col), blur=16)
    d = ImageDraw.Draw(img_pil)
    d.ellipse([x - r * 0.55, y - r * 0.55, x + r * 0.55, y + r * 0.55],
              fill=(255, 244, 210))
    return img_pil


def draw_sigil(d, cx, cy, r, rot, col=CYAN, lw=4):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=lw)
    d.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72],
              outline=col, width=max(2, lw - 1))
    for k in range(8):
        a = rot + k * math.pi / 4
        x1 = cx + math.cos(a) * r * 0.72
        y1 = cy + math.sin(a) * r * 0.72
        x2 = cx + math.cos(a) * r
        y2 = cy + math.sin(a) * r
        d.line([(x1, y1), (x2, y2)], fill=col, width=lw)
    # inner triangle
    pts = []
    for k in range(3):
        a = rot + k * 2 * math.pi / 3 - math.pi / 2
        pts.append((cx + math.cos(a) * r * 0.45,
                    cy + math.sin(a) * r * 0.45))
    d.polygon(pts, outline=GOLD, width=max(2, lw - 1))


def chrome_gradient(size, top_col, bot_col):
    h = size[1]
    grad = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    t = np.array(top_col, dtype=np.float32)
    b = np.array(bot_col, dtype=np.float32)
    arr = t[None, :, None] * (1 - grad[:, :, None]) + b[None, :, None] * grad[:, :, None]
    arr = np.repeat(arr, size[0], axis=1)
    return arr


# --------------------------------------------------------------------- shots
PALETTES = [
    [(255, 120, 190), (140, 90, 255), (90, 200, 255), (255, 170, 120)],
    [(255, 90, 160), (120, 80, 240), (60, 180, 255), (255, 140, 90)],
    [(90, 220, 255), (150, 100, 255), (255, 110, 190), (120, 255, 220)],
    [(200, 200, 220), (140, 90, 255), (90, 200, 255), (255, 150, 100)],
    [(255, 170, 90), (255, 90, 170), (110, 90, 255), (90, 220, 255)],
    [(120, 230, 255), (255, 200, 110), (160, 100, 255), (255, 120, 180)],
    [(90, 255, 200), (140, 100, 255), (255, 120, 190), (120, 200, 255)],
    [(255, 150, 110), (255, 110, 190), (140, 90, 255), (255, 210, 120)],
]


def render_frame(fi):
    shot = min(fi // SHOT_LEN, SHOTS - 1)
    local = fi - shot * SHOT_LEN
    t = fi / FPS
    lt = local / SHOT_LEN  # 0..1 within shot
    rng = np.random.default_rng(1000 + shot)

    base = make_nebula(700 + shot, PALETTES[shot])
    # slow nebula drift
    drift = int(6 * math.sin(t * 0.12 + shot))
    base = np.roll(base, drift, axis=1)
    base = apply_stars(base, make_stars(42 + shot), t + shot * 3)
    img = to_pil(vignette(base))
    d = ImageDraw.Draw(img)

    if shot == 0:
        # Opening: ridge, ringed planet, traveller, title
        draw_planet(d, 570, 430, 140)
        img = add_glow(img, lambda dd: dd.ellipse([430, 290, 710, 570],
                                                  outline=(255, 200, 140),
                                                  width=6), blur=22)
        d = ImageDraw.Draw(img)
        # ridge
        d.polygon([(0, 1080), (180, 1000), (420, 1060), (720, 980),
                   (720, 1280), (0, 1280)], fill=(16, 8, 34))
        d.polygon([(0, 1080), (180, 1000), (420, 1060), (720, 980)],
                  outline=(90, 60, 160), width=3)
        bob = 3 * math.sin(t * 1.4)
        sx, sy = draw_traveller(d, 300, 1065, 1.05, bob=bob)
        img = draw_staff_orb(img, sx, sy, 16)
        d = ImageDraw.Draw(img)
        title = ImageFont.truetype(FONT_TITLE, 92)
        sub = ImageFont.truetype(FONT_SUB, 30)
        d.text((360, 150), "ASTRAL AGE", font=title, fill=(255, 240, 210),
               anchor="mm", stroke_width=2, stroke_fill=(40, 10, 80))
        d.text((360, 215), "A  O N E - M I N U T E  P I L O T", font=sub,
               fill=(190, 220, 255), anchor="mm")
        d.text((360, 1180), "EPISODE ONE · THE HOODED TRAVELLER",
               font=ImageFont.truetype(FONT_SUB, 24), fill=(200, 190, 255),
               anchor="mm")
    elif shot == 1:
        # Chrome pyramid over magenta nebula sea
        cx, cy, s = 360, 700, 330
        pts = [(cx, cy - s), (cx - s * 0.95, cy + s * 0.62),
               (cx + s * 0.95, cy + s * 0.62)]
        d.polygon(pts, fill=(150, 160, 200))
        d.polygon([(cx, cy - s), (cx, cy + s * 0.62),
                   (cx + s * 0.95, cy + s * 0.62)], fill=(210, 215, 235))
        d.polygon(pts, outline=(255, 255, 255), width=4)
        # glow horizon
        img = add_glow(img, lambda dd: dd.ellipse(
            [60, 980, 660, 1120], fill=(255, 120, 190)), blur=40,
            strength=0.5)
        d = ImageDraw.Draw(img)
        d.polygon([(0, 1080), (720, 1080), (720, 1280), (0, 1280)],
                  fill=(20, 6, 40))
        # small traveller watching from the ridge
        draw_traveller(d, 150, 1090, 0.55, bob=2 * math.sin(t * 1.2))
    elif shot == 2:
        # Glowing sigil portal
        rot = t * 0.25
        img = add_glow(img, lambda dd: draw_sigil(
            dd, 360, 560, 250, rot), blur=26)
        d = ImageDraw.Draw(img)
        draw_sigil(d, 360, 560, 250, rot)
        draw_sigil(d, 360, 560, 250, rot, col=GOLD, lw=2)
        # portal light column
        img = add_glow(img, lambda dd: dd.rectangle(
            [330, 560, 390, 1280], fill=(120, 220, 255)), blur=30,
            strength=0.45)
        d = ImageDraw.Draw(img)
        d.polygon([(0, 1150), (720, 1150), (720, 1280), (0, 1280)],
                  fill=(10, 6, 30))
    elif shot == 3:
        # Chrome spheres + walking traveller
        for (cx, cy, r, shade) in [(200, 420, 110, 1.0), (500, 300, 80, 0.85),
                                   (560, 620, 130, 1.0), (150, 700, 70, 0.8)]:
            img = add_glow(img, lambda dd, cx=cx, cy=cy, r=r: dd.ellipse(
                [cx - r, cy - r, cx + r, cy + r], outline=(200, 220, 255),
                width=5), blur=14)
            d = ImageDraw.Draw(img)
            d.ellipse([cx - r, cy - r, cx + r, cy + r],
                      fill=(int(170 * shade), int(175 * shade),
                            int(200 * shade)))
            d.ellipse([cx - r * 0.45, cy - r * 0.55, cx - r * 0.05,
                       cy - r * 0.15], fill=(205, 210, 230))
            d.ellipse([cx - r * 0.3, cy + r * 0.45, cx + r * 0.5,
                       cy + r * 0.8], fill=(90, 95, 130))
        d = ImageDraw.Draw(img)
        d.polygon([(0, 1000), (720, 940), (720, 1280), (0, 1280)],
                  fill=(14, 8, 32))
        walk = 120 + lt * 480  # traveller walks across the frame
        draw_traveller(d, walk, 1010, 0.6, bob=abs(math.sin(t * 3)) * -6)
    elif shot == 4:
        # Comet + chrome torus
        img = add_glow(img, lambda dd: dd.ellipse(
            [180, 380, 540, 740], outline=(220, 235, 255), width=26),
            blur=20)
        d = ImageDraw.Draw(img)
        d.ellipse([180, 380, 540, 740], outline=(240, 245, 255), width=10)
        d.ellipse([180, 380, 540, 740], outline=(120, 130, 170), width=3)
        # comet streak
        cx, cy = 620 - lt * 260, 180 + lt * 160
        img = add_glow(img, lambda dd: dd.line(
            [(cx + 150, cy - 90), (cx, cy)], fill=(255, 240, 200), width=10),
            blur=12)
        d = ImageDraw.Draw(img)
        d.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=(255, 250, 220))
        draw_traveller(d, 360, 1120, 0.7, bob=2 * math.sin(t * 1.3))
        d.polygon([(0, 1120), (720, 1120), (720, 1280), (0, 1280)],
                  fill=(12, 6, 30))
    elif shot == 5:
        # Constellation sigil: stars joined, traveller reaching up
        pts = [(180, 300), (330, 210), (480, 330), (560, 480), (420, 620),
               (260, 560), (180, 300)]
        img = add_glow(img, lambda dd: dd.line(pts, fill=CYAN, width=5),
                       blur=14)
        d = ImageDraw.Draw(img)
        d.line(pts, fill=(200, 245, 255), width=3)
        for (x, y) in pts[:-1]:
            d.ellipse([x - 10, y - 10, x + 10, y + 10], fill=(255, 255, 255))
        img = add_glow(img, lambda dd: draw_sigil(
            dd, 360, 420, 120, -t * 0.2, col=GOLD, lw=3), blur=16)
        d = ImageDraw.Draw(img)
        draw_sigil(d, 360, 420, 120, -t * 0.2, col=GOLD, lw=3)
        d.polygon([(0, 1050), (720, 1050), (720, 1280), (0, 1280)],
                  fill=(12, 6, 30))
        sx, sy = draw_traveller(d, 360, 1060, 0.85, staff_up=True,
                                bob=2 * math.sin(t * 1.2))
        img = draw_staff_orb(img, sx, sy, 13)
    elif shot == 6:
        # Aurora bands over chrome spires
        for k, (y0, col, amp) in enumerate(
                [(300, (90, 255, 200), 40), (420, (140, 120, 255), 55),
                 (540, (255, 120, 190), 35)]):
            band_pts = []
            for x in range(0, W + 20, 20):
                y = y0 + amp * math.sin(x / 130.0 + t * 0.7 + k * 2)
                band_pts.append((x, y))
            img = add_glow(img, lambda dd, bp=band_pts, c=col: dd.line(
                bp, fill=c, width=16), blur=24, strength=0.6)
        d = ImageDraw.Draw(img)
        # chrome spires
        for (x, wdt, hgt) in [(60, 70, 420), (180, 90, 560), (330, 60, 380),
                              (430, 100, 620), (580, 70, 460)]:
            d.rectangle([x, 1080 - hgt, x + wdt, 1080],
                        fill=(150, 155, 190))
            d.polygon([(x, 1080 - hgt), (x + wdt / 2, 1080 - hgt - 70),
                       (x + wdt, 1080 - hgt)], fill=(215, 220, 240))
            d.line([(x + 8, 1080 - hgt), (x + 8, 1080)], fill=(230, 235, 255),
                   width=3)
            # glowing tip
            tx, ty = x + wdt / 2, 1080 - hgt - 70
            img = add_glow(img, lambda dd, tx=tx, ty=ty: dd.ellipse(
                [tx - 8, ty - 8, tx + 8, ty + 8], fill=(140, 230, 255)),
                blur=10)
            d = ImageDraw.Draw(img)
            d.ellipse([tx - 5, ty - 5, tx + 5, ty + 5], fill=(220, 245, 255))
        d.polygon([(0, 1080), (720, 1080), (720, 1280), (0, 1280)],
                  fill=(10, 6, 28))
    else:
        # Shot 8 — bookend: traveller returns, staff raised, dawn + planet
        draw_planet(d, 520, 300, 120)
        img = add_glow(img, lambda dd: dd.ellipse([400, 180, 640, 420],
                                                  outline=(255, 200, 140),
                                                  width=6), blur=20)
        d = ImageDraw.Draw(img)
        # dawn horizon glow
        img = add_glow(img, lambda dd: dd.ellipse(
            [60, 900, 660, 1120], fill=(255, 170, 110)), blur=46,
            strength=0.55)
        d = ImageDraw.Draw(img)
        d.polygon([(0, 1020), (720, 1020), (720, 1280), (0, 1280)],
                  fill=(18, 8, 36))
        # faint sigil behind traveller
        draw_sigil(d, 360, 780, 190, t * 0.15, col=(150, 140, 255), lw=3)
        bob = 3 * math.sin(t * 1.4)
        sx, sy = draw_traveller(d, 360, 1030, 1.05, bob=bob, staff_up=True)
        img = draw_staff_orb(img, sx, sy, 18)
        d = ImageDraw.Draw(img)
        d.text((360, 1160), "THE JOURNEY BEGINS",
               font=ImageFont.truetype(FONT_SUB, 30), fill=(255, 230, 190),
               anchor="mm", stroke_width=1, stroke_fill=(40, 10, 80))
    return img


# --------------------------------------------------------------------- audio
def make_audio():
    sr = 44100
    n = sr * DUR
    t = np.arange(n, dtype=np.float32) / sr
    # chord roots (Hz) changing every 15 s: Am9, Fmaj7, Cmaj7, Gadd9
    chords = [
        [110.0, 130.81, 164.81, 196.0, 246.94],   # A2 C3 E3 G3 B3
        [87.31, 110.0, 130.81, 164.81],           # F2 A2 C3 E3
        [130.81, 164.81, 196.0, 246.94],          # C3 E3 G3 B3
        [98.0, 123.47, 146.83, 220.0],            # G2 B2 D3 A3
    ]
    y = np.zeros(n, dtype=np.float32)
    for ci, freqs in enumerate(chords):
        s0, s1 = ci * 15 * sr, (ci + 1) * 15 * sr
        seg = np.arange(s1 - s0, dtype=np.float32) / sr
        # slow attack / release envelope
        env = np.minimum(1.0, seg / 3.0) * np.minimum(
            1.0, (15.0 - seg) / 3.0)
        env = np.clip(env, 0, 1) ** 1.5
        for f in freqs:
            y[s0:s1] += (0.10 * np.sin(2 * np.pi * f * seg)
                         + 0.04 * np.sin(2 * np.pi * f * 2 * seg)
                         + 0.02 * np.sin(2 * np.pi * f * 0.5 * seg)) * env
    # soft pentatonic arpeggio, one note every 0.5 s
    scale = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]
    rng = np.random.default_rng(7)
    notes = rng.choice(scale, size=DUR * 2)
    for i, f in enumerate(notes):
        s0 = int(i * 0.5 * sr)
        ln = min(int(0.9 * sr), n - s0)
        if ln <= 0:
            break
        seg = np.arange(ln, dtype=np.float32) / sr
        env = np.exp(-seg * 3.0)
        y[s0:s0 + ln] += 0.06 * np.sin(2 * np.pi * f * seg) * env
    # low drone
    y += 0.05 * np.sin(2 * np.pi * 55.0 * t)
    y = np.clip(y * 0.9, -1, 1)
    pcm = (y * 32767).astype(np.int16)
    import wave
    with wave.open(AUDIO_WAV, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return AUDIO_WAV


# ---------------------------------------------------------------------- main
def main():
    only_preview = "--preview" in sys.argv
    if only_preview:
        os.makedirs(PREVIEW_DIR, exist_ok=True)
        for s in range(SHOTS):
            fi = s * SHOT_LEN + SHOT_LEN // 2
            render_frame(fi).save(
                os.path.join(PREVIEW_DIR, f"shot{s + 1}.png"))
        print("preview frames in", PREVIEW_DIR)
        return
    make_audio()
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "pipe:0",
           "-i", AUDIO_WAV,
           "-vf", "scale=1080:1920",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium",
           "-crf", "20",
           "-c:a", "aac", "-b:a", "128k", "-shortest", VIDEO]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(NFRAMES):
        img = render_frame(fi)
        try:
            proc.stdin.write(np.asarray(img, dtype=np.uint8).tobytes())
        except BrokenPipeError:
            break
        if fi % 100 == 0:
            print(f"frame {fi}/{NFRAMES}", flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise SystemExit(f"ffmpeg failed rc={proc.returncode}")
    print("wrote", VIDEO)


if __name__ == "__main__":
    main()
