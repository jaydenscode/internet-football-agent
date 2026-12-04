"""Renders branded 1080x1350 post graphics (4:5 portrait = biggest footprint in the Facebook feed).

Templates:
  headline      - breaking news / trending story card
  this_or_that  - two-option "who you taking?" card (comment A or B)
  hot_take      - big quote card, "agree or disagree?"
  lineup        - build-your-lineup / rank-these list with slots
  stat          - one giant number with context

All graphics are original designs (text + shapes) so nothing here reuses other people's photos.
"""
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config

W, H = 1080, 1350
MARGIN = 70
WHITE = (255, 255, 255)
GRAY = (190, 196, 210)

FONT_DIR = config.ASSETS_DIR / "fonts"
HEADLINE_FONTS = [
    FONT_DIR / "Anton-Regular.ttf",
    Path("/System/Library/Fonts/Supplemental/Impact.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]
BODY_FONTS = [
    FONT_DIR / "ArchivoBlack-Regular.ttf",
    Path("/System/Library/Fonts/Supplemental/Arial Black.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]


def _first_existing(paths: List[Path]) -> str:
    for p in paths:
        if p.exists():
            return str(p)
    raise FileNotFoundError(f"No usable font found. Put a .ttf in {FONT_DIR}")


HEAD = _first_existing(HEADLINE_FONTS)
BODY = _first_existing(BODY_FONTS)


def _rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


PRIMARY = _rgb(config.BRAND_PRIMARY)
SECONDARY = _rgb(config.BRAND_SECONDARY)
BG = _rgb(config.BRAND_BG)


def _shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


# ---------------------------------------------------------------- text helpers
def _wrap(draw, text: str, font, max_w: int) -> List[str]:
    lines: List[str] = []
    for para in text.split("\n"):
        words, cur = para.split(), ""
        for w in words:
            trial = (cur + " " + w).strip()
            if draw.textlength(trial, font=font) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def fit_text(draw, text: str, font_path: str, box_w: int, box_h: int,
             max_size: int = 160, min_size: int = 28, spacing: float = 1.08):
    """Largest font size where the wrapped text fits in the box."""
    size = max_size
    while size >= min_size:
        font = ImageFont.truetype(font_path, size)
        lines = _wrap(draw, text, font, box_w)
        widest = max(draw.textlength(l, font=font) for l in lines) if lines else 0
        line_h = int(size * spacing)
        if widest <= box_w and line_h * len(lines) <= box_h:
            return font, lines, line_h
        size -= 4
    font = ImageFont.truetype(font_path, min_size)
    return font, _wrap(draw, text, font, box_w), int(min_size * spacing)


def draw_block(draw, text: str, font_path: str, x: int, y: int, box_w: int, box_h: int,
               fill=WHITE, align: str = "left", valign: str = "top", max_size: int = 160,
               min_size: int = 28, spacing: float = 1.08, shadow: bool = True) -> int:
    """Draws fitted text; returns the y coordinate where the text ends."""
    if not text:
        return y
    font, lines, line_h = fit_text(draw, text, font_path, box_w, box_h, max_size, min_size, spacing)
    total = line_h * len(lines)
    if valign == "center":
        y += (box_h - total) // 2
    elif valign == "bottom":
        y += box_h - total
    for line in lines:
        lw = draw.textlength(line, font=font)
        lx = x + (box_w - lw) / 2 if align == "center" else x
        if shadow:
            draw.text((lx + 4, y + 5), line, font=font, fill=(0, 0, 0))
        draw.text((lx, y), line, font=font, fill=fill)
        y += line_h
    return y


def _pill(draw, x, y, text, fill=PRIMARY, size=38):
    font = ImageFont.truetype(BODY, size)
    tw = draw.textlength(text, font=font)
    pad_x, h = 26, int(size * 1.7)
    draw.rounded_rectangle([x, y, x + tw + pad_x * 2, y + h], radius=h // 2, fill=fill)
    draw.text((x + pad_x, y + (h - size) // 2 - size * 0.12), text, font=font, fill=WHITE)
    return y + h


# ---------------------------------------------------------------- background
def _background() -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    top, bottom = _shade(BG, 1.9), BG
    px = img.load()
    for yy in range(H):
        t = yy / H
        col = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
        for xx in range(W):
            px[xx, yy] = col
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    # yard lines
    for yy in range(140, H - 140, 110):
        od.line([(0, yy), (W, yy)], fill=(255, 255, 255, 14), width=3)
        for xx in (W * 0.33, W * 0.66):
            od.line([(xx - 12, yy), (xx + 12, yy)], fill=(255, 255, 255, 28), width=3)
    # diagonal accent glow in the corner
    od.polygon([(W, 0), (W, 380), (W - 520, 0)], fill=(*PRIMARY, 60))
    od.polygon([(W, 0), (W, 220), (W - 300, 0)], fill=(*PRIMARY, 120))
    overlay = overlay.filter(ImageFilter.GaussianBlur(1))
    img.paste(overlay, (0, 0), overlay)
    return img


def _footer(draw, cta: str = ""):
    if cta:
        font, lines, lh = fit_text(draw, cta.upper(), BODY, W - 2 * MARGIN - 40, 70, 46, 26)
        y0 = H - 230
        draw.rectangle([0, y0, W, y0 + 100], fill=PRIMARY)
        text = lines[0]
        tw = draw.textlength(text, font=font)
        draw.text(((W - tw) / 2, y0 + (100 - lh) / 2), text, font=font, fill=WHITE)
    draw.rectangle([0, H - 110, W, H], fill=_shade(BG, 0.6))
    draw.rectangle([0, H - 110, W, H - 104], fill=PRIMARY)
    f = ImageFont.truetype(BODY, 34)
    draw.text((MARGIN, H - 78), config.PAGE_NAME.upper(), font=f, fill=WHITE)
    hw = draw.textlength(config.PAGE_HANDLE, font=f)
    draw.text((W - MARGIN - hw, H - 78), config.PAGE_HANDLE, font=f, fill=GRAY)


# ---------------------------------------------------------------- photos
def _cover(path: str, w: int, h: int, fx: float = 0.5, fy: float = 0.35) -> Image.Image:
    """Scale the photo to fill w x h, cropping around the subject at (fx, fy)."""
    im = Image.open(path).convert("RGB")
    scale = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * scale + 0.5)), max(h, int(im.height * scale + 0.5))), Image.LANCZOS)
    left = int(min(max(fx * im.width - w / 2, 0), im.width - w))
    top = int(min(max(fy * im.height - h * 0.4, 0), im.height - h))
    return im.crop((left, top, left + w, top + h))


def _vertical_fade(w: int, h: int, color, start: float, end_alpha: int = 255, top_alpha: int = 0) -> Image.Image:
    """RGBA overlay: transparent (top_alpha) until `start` (fraction of h), then fades to color."""
    ov = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(ov)
    for yy in range(h):
        t = yy / h
        a = top_alpha if t < start else int(top_alpha + (end_alpha - top_alpha) * ((t - start) / (1 - start)) ** 1.3)
        d.line([(0, yy), (w, yy)], fill=(*color, a))
    return ov


def _hero(img: Image.Image, photo: Dict, height: int):
    """Photo across the top of the graphic, fading into the background."""
    band = _cover(photo["path"], W, height, photo.get("fx", 0.5), photo.get("fy", 0.35)).convert("RGBA")
    band.alpha_composite(_vertical_fade(W, height, (0, 0, 0), 0.0, 60, 60))
    band.alpha_composite(_vertical_fade(W, height, BG, 0.45))
    img.paste(band.convert("RGB"), (0, 0))


def _full_bleed(img: Image.Image, photo: Dict, darkness: int = 150):
    """Photo behind the whole graphic, darkened so text stays readable."""
    full = _cover(photo["path"], W, H, photo.get("fx", 0.5), photo.get("fy", 0.35)).convert("RGBA")
    full.alpha_composite(Image.new("RGBA", (W, H), (*BG, darkness)))
    full.alpha_composite(_vertical_fade(W, H, BG, 0.55))
    img.paste(full.convert("RGB"), (0, 0))


# ---------------------------------------------------------------- templates
def _headline(img, draw, g, photos):
    if photos:
        _hero(img, photos[0], 820)
        _pill(draw, MARGIN, 60, (g.get("kicker") or "BREAKING").upper())
        y = draw_block(draw, g["title"].upper(), HEAD, MARGIN, 470, W - 2 * MARGIN, 400,
                       valign="bottom", max_size=140, min_size=54)
    else:
        y = _pill(draw, MARGIN, 90, (g.get("kicker") or "BREAKING").upper())
        y = draw_block(draw, g["title"].upper(), HEAD, MARGIN, y + 40, W - 2 * MARGIN, 640, max_size=170, min_size=60)
    draw.rectangle([MARGIN, y + 25, MARGIN + 180, y + 37], fill=PRIMARY)
    draw_block(draw, g.get("subtitle", ""), BODY, MARGIN, y + 70, W - 2 * MARGIN, (H - 250) - (y + 90),
               fill=GRAY, max_size=50, min_size=26, spacing=1.3, shadow=False)


def _this_or_that(img, draw, g, photos):
    y = _pill(draw, MARGIN, 80, (g.get("kicker") or "WHO YOU TAKING?").upper())
    draw_block(draw, g["title"].upper(), HEAD, MARGIN, y + 25, W - 2 * MARGIN, 190,
               align="left", valign="center", max_size=110, min_size=48)
    top, bottom = y + 250, H - 260
    mid = W // 2
    photos = (photos + [None, None])[:2]
    for i, (label, text, color) in enumerate((("A", g["option_a"], PRIMARY), ("B", g["option_b"], SECONDARY))):
        x0 = 40 if i == 0 else mid + 10
        x1 = mid - 10 if i == 0 else W - 40
        pw, ph = x1 - x0, bottom - top
        photo = photos[i]
        if photo:
            panel = _cover(photo["path"], pw, ph, photo.get("fx", 0.5), photo.get("fy", 0.35)).convert("RGBA")
            panel.alpha_composite(_vertical_fade(pw, ph, _shade(color, 0.35), 0.45, 245))
            mask = Image.new("L", (pw, ph), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw - 1, ph - 1], radius=28, fill=255)
            img.paste(panel.convert("RGB"), (x0, top), mask)
            draw.rounded_rectangle([x0, top, x1, bottom], radius=28, outline=color, width=8)
            r = 52
            draw.ellipse([x0 + 22, top + 22, x0 + 22 + 2 * r, top + 22 + 2 * r], fill=color, outline=WHITE, width=4)
            lf = ImageFont.truetype(HEAD, 74)
            lw = draw.textlength(label, font=lf)
            draw.text((x0 + 22 + r - lw / 2, top + 22 + r - 50), label, font=lf, fill=WHITE)
            draw_block(draw, text.upper(), HEAD, x0 + 24, bottom - 250, pw - 48, 220,
                       align="center", valign="bottom", max_size=96, min_size=34)
        else:
            draw.rounded_rectangle([x0, top, x1, bottom], radius=28, fill=_shade(color, 0.85))
            draw.rounded_rectangle([x0 + 8, top + 8, x1 - 8, bottom - 8], radius=24, outline=_shade(color, 1.35), width=4)
            lf = ImageFont.truetype(HEAD, 150)
            lw = draw.textlength(label, font=lf)
            draw.text(((x0 + x1 - lw) / 2, top + 30), label, font=lf, fill=WHITE)
            draw_block(draw, text.upper(), HEAD, x0 + 30, top + 230, pw - 60, ph - 270,
                       align="center", valign="center", max_size=110, min_size=36)
    cy = top + (bottom - top) // 2 if any(photos) else top + 115
    draw.ellipse([mid - 75, cy - 75, mid + 75, cy + 75], fill=BG, outline=WHITE, width=6)
    vf = ImageFont.truetype(HEAD, 80)
    vw = draw.textlength("VS", font=vf)
    draw.text((mid - vw / 2, cy - 50), "VS", font=vf, fill=WHITE)


def _hot_take(img, draw, g, photos):
    if photos:
        _full_bleed(img, photos[0], 165)
    y = _pill(draw, MARGIN, 90, (g.get("kicker") or "HOT TAKE").upper())
    qf = ImageFont.truetype(HEAD, 360)
    draw.text((MARGIN - 10, y - 20), "“", font=qf, fill=PRIMARY)
    end = draw_block(draw, g["title"].upper(), HEAD, MARGIN, y + 230, W - 2 * MARGIN, 520,
                     valign="center", max_size=140, min_size=56)
    if g.get("subtitle"):
        draw_block(draw, g["subtitle"], BODY, MARGIN, end + 30, W - 2 * MARGIN, (H - 260) - (end + 40),
                   fill=GRAY if not photos else WHITE, max_size=44, min_size=26, spacing=1.3, shadow=bool(photos))


def _lineup(img, draw, g, photos):
    y = _pill(draw, MARGIN, 80, (g.get("kicker") or "BUILD YOUR LINEUP").upper())
    y = draw_block(draw, g["title"].upper(), HEAD, MARGIN, y + 25, W - 2 * MARGIN, 220, max_size=110, min_size=48)
    items = [i for i in g.get("items", []) if i.strip()][:8] or ["QB", "RB", "WR", "TE"]
    top, bottom = y + 35, H - 270
    gap = 18
    row_h = min(120, (bottom - top - gap * (len(items) - 1)) // len(items))
    for n, item in enumerate(items):
        ry = top + n * (row_h + gap)
        label, _, rest = item.partition(":")
        draw.rounded_rectangle([MARGIN, ry, W - MARGIN, ry + row_h], radius=18, fill=_shade(BG, 2.2))
        lw = 200
        draw.rounded_rectangle([MARGIN, ry, MARGIN + lw, ry + row_h], radius=18, fill=PRIMARY)
        draw_block(draw, label.strip().upper(), HEAD, MARGIN + 10, ry + 8, lw - 20, row_h - 16,
                   align="center", valign="center", max_size=70, min_size=24, shadow=False)
        if rest.strip():
            draw_block(draw, rest.strip().upper(), HEAD, MARGIN + lw + 30, ry + 10, W - 2 * MARGIN - lw - 60,
                       row_h - 20, valign="center", max_size=64, min_size=24, shadow=False)
        else:
            ly = ry + row_h - 30
            draw.line([(MARGIN + lw + 40, ly), (W - MARGIN - 40, ly)], fill=GRAY, width=4)


def _stat(img, draw, g, photos):
    if photos:
        _full_bleed(img, photos[0], 150)
    y = _pill(draw, MARGIN, 90, (g.get("kicker") or "BY THE NUMBERS").upper())
    end = draw_block(draw, g.get("stat_value", ""), HEAD, MARGIN, y + 30, W - 2 * MARGIN, 420,
                     fill=PRIMARY, align="center", valign="center", max_size=400, min_size=90, spacing=1.0)
    end = draw_block(draw, (g.get("stat_label") or "").upper(), HEAD, MARGIN, end + 10, W - 2 * MARGIN, 230,
                     align="center", valign="center", max_size=100, min_size=44)
    draw_block(draw, g.get("title", ""), BODY, MARGIN, end + 30, W - 2 * MARGIN, (H - 260) - (end + 40),
               fill=GRAY if not photos else WHITE, align="center", max_size=46, min_size=26, spacing=1.3,
               shadow=bool(photos))


TEMPLATES = {
    "headline": _headline,
    "this_or_that": _this_or_that,
    "hot_take": _hot_take,
    "lineup": _lineup,
    "stat": _stat,
}


def render(graphic: Dict, out_path: Path, photos: Optional[List[Dict]] = None) -> Path:
    """photos: list of {"path", "fx", "fy"}; for this_or_that it's [option A, option B] (either may be None)."""
    photos = list(photos or [])
    img = _background()
    draw = ImageDraw.Draw(img)
    template = graphic.get("template")
    if template != "this_or_that":
        photos = [p for p in photos if p][:1]
    TEMPLATES.get(template, _headline)(img, draw, graphic, photos)
    draw = ImageDraw.Draw(img)
    _footer(draw, graphic.get("cta", ""))
    img.save(out_path, "PNG", optimize=True)
    return out_path


def render_samples():
    samples = [
        {"template": "headline", "kicker": "REPORT", "title": "NFLPA launches review of Jalen Hurts' medical diagnosis",
         "subtitle": "The union and league are looking into how the Eagles QB's injury was handled.", "cta": "Should the Eagles be worried?"},
        {"template": "this_or_that", "kicker": "Who you taking?", "title": "Prime QB for one playoff drive",
         "option_a": "Peyton Manning", "option_b": "Joe Montana", "cta": "Comment A or B"},
        {"template": "hot_take", "title": "McVay has lost his fastball", "subtitle": "Rams play-calling vs the Chiefs raised real questions.",
         "cta": "Agree or disagree?"},
        {"template": "lineup", "kicker": "Build your lineup", "title": "All-time college offense. One player per slot.",
         "items": ["QB", "RB", "WR", "WR", "TE", "COACH"], "cta": "Drop your lineup below"},
        {"template": "stat", "kicker": "By the numbers", "stat_value": "23", "stat_label": "Months since his last game",
         "title": "Justin Tucker went 3-for-3 on field goals in his Chiefs debut.", "cta": "Was it worth the signing?"},
    ]
    for s in samples:
        p = render(s, config.OUTPUT_DIR / f"sample_{s['template']}.png")
        print(p)


if __name__ == "__main__":
    render_samples()
