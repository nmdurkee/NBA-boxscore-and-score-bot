"""
draw_cards.py
-------------
Renders Card*.txt files as trading-card-style PNG images saved alongside
the .txt files in Cards/  (Card1.txt → Card1.png, etc.).

Card anatomy:
  PROP  — slate-blue bg, gold border, team logo behind circular headshot,
           player name / stat / line in serif font, UNDER ← / → OVER
           pill buttons, dark footer with opponent + date.
  GAME  — same frame, two team logos side-by-side, moneyline pick buttons.

Requirements:
    pip install pillow requests
"""

import os
import io
import re
import math
from datetime import date as _date

import requests
from PIL import Image, ImageDraw, ImageFont

CARDS_DIR = "Cards"          # .txt and .png live together here

# ── Dimensions ────────────────────────────────────────────────────
CARD_W  = 480
PROP_H  = 660
GAME_H  = 555

# ── Palette ───────────────────────────────────────────────────────
BG_CARD   = ( 86, 100, 116)   # slate blue-grey card face
BG_BOTTOM = (210, 214, 224)   # light panel (buttons)
BG_FOOTER = ( 26,  32,  48)   # dark navy footer
GOLD      = (198, 163,  65)   # border / ornaments
GOLD_DIM  = (145, 118,  45)   # inner border / secondary gold
TEXT_CARD = (238, 242, 248)   # white text on card
TEXT_DIM  = (170, 178, 195)   # dimmed text on card
TEXT_DARK = ( 22,  26,  42)   # dark text on light panel
BTN_BG    = (195, 199, 212)   # button pill fill
BTN_BD    = ( 55,  62,  82)   # button border

# ── Image URLs + local asset paths ────────────────────────────────
HEADSHOT_URL = "https://cdn.nba.com/headshots/nba/latest/1040x760/{pid}.png"
LOGO_URL     = "https://a.espncdn.com/i/teamlogos/nba/500/{abbr}.png"

# NBA abbreviation → ESPN abbreviation where they differ
_ESPN_ABBR_MAP = {
    "gsw": "gs",
    "nop": "no",
    "nyk": "ny",
    "sas": "sa",
    "uta": "utah",
    "wsh": "wsh",
}

def _espn(abbr: str) -> str:
    return _ESPN_ABBR_MAP.get(abbr.lower(), abbr.lower())

_BASE        = os.path.dirname(__file__)
HEADSHOT_DIR = os.path.join(_BASE, "Assets", "headshots")
LOGO_DIR     = os.path.join(_BASE, "Assets", "logos")

_img_cache: dict = {}


def _load(path_or_url: str) -> Image.Image | None:
    """Load from a file path or URL, with in-memory cache."""
    if path_or_url in _img_cache:
        return _img_cache[path_or_url]
    try:
        if os.path.exists(path_or_url):
            img = Image.open(path_or_url).convert("RGBA")
        else:
            r = requests.get(path_or_url, timeout=10,
                             headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            img = Image.open(io.BytesIO(r.content)).convert("RGBA")
        _img_cache[path_or_url] = img
        return img
    except Exception as e:
        print(f"    load failed ({os.path.basename(path_or_url)}): {e}")
        return None


def fetch_logo(abbr: str) -> Image.Image | None:
    """Local file (by NBA abbr) first, then ESPN CDN (mapped abbr)."""
    local = os.path.join(LOGO_DIR, f"{abbr.lower()}.png")
    if os.path.exists(local):
        return _load(local)
    return _load(LOGO_URL.format(abbr=_espn(abbr)))


def fetch_headshot(pid: str) -> Image.Image | None:
    """Local file first, then NBA CDN."""
    local = os.path.join(HEADSHOT_DIR, f"{pid}.png")
    return _load(local) if os.path.exists(local) else _load(HEADSHOT_URL.format(pid=pid))


# ── Fonts ─────────────────────────────────────────────────────────

_FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
_BOXSCORE = os.path.join(os.path.dirname(__file__), "..", "BoxscoreApp", "fonts")


def _dl_gfont(family: str, filename: str) -> str | None:
    """Download a Google Font TTF and return its local path."""
    for d in [_FONT_DIR, _BOXSCORE]:
        p = os.path.join(d, filename)
        if os.path.exists(p):
            return p
    os.makedirs(_FONT_DIR, exist_ok=True)
    path = os.path.join(_FONT_DIR, filename)
    try:
        ua  = "Mozilla/4.0 (compatible; MSIE 6.0; Windows NT 5.1)"
        css = requests.get(
            f"https://fonts.googleapis.com/css?family={family.replace(' ', '+')}",
            headers={"User-Agent": ua}, timeout=10
        ).text
        m = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.ttf)\)", css)
        if m:
            data = requests.get(m.group(1), timeout=10).content
            with open(path, "wb") as f:
                f.write(data)
            print(f"Downloaded {family} → {path}")
            return path
    except Exception as e:
        print(f"Warning: could not download {family}: {e}")
    return None


def _sys(*candidates: str) -> str | None:
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


# Serif  — used for player name, stat label, line value
_SERIF = (
    _dl_gfont("Cinzel", "Cinzel-Regular.ttf") or
    _sys("C:/Windows/Fonts/georgia.ttf",
         "C:/Windows/Fonts/palatia.ttf",
         "/usr/share/fonts/truetype/freefont/FreeSerif.ttf")
)

# Sans   — used for buttons, badges, footer
_SANS = (
    _dl_gfont("Bebas Neue", "BebasNeue-Regular.ttf") or
    _sys("C:/Windows/Fonts/arialbd.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
)


def serif(size: int) -> ImageFont.FreeTypeFont:
    if _SERIF:
        try:
            return ImageFont.truetype(_SERIF, size)
        except Exception:
            pass
    return ImageFont.load_default()


def sans(size: int) -> ImageFont.FreeTypeFont:
    if _SANS:
        try:
            return ImageFont.truetype(_SANS, size)
        except Exception:
            pass
    return ImageFont.load_default()


# ── Drawing utilities ─────────────────────────────────────────────

def cx(draw: ImageDraw.ImageDraw, text: str, fnt, y: int, color,
       width: int = CARD_W):
    """Draw text horizontally centred."""
    bb = draw.textbbox((0, 0), text, font=fnt)
    draw.text(((width - bb[2] + bb[0]) // 2, y), text, font=fnt, fill=color)


def paste_logo(base: Image.Image, logo: Image.Image,
               cx_: int, cy_: int, size: int, opacity: float = 1.0):
    logo = logo.resize((size, size), Image.LANCZOS).convert("RGBA")
    if opacity < 1.0:
        r, g, b, a = logo.split()
        a = a.point(lambda p: int(p * opacity))
        logo = Image.merge("RGBA", (r, g, b, a))
    base.paste(logo, (cx_ - size // 2, cy_ - size // 2), logo)


def circle_headshot(img: Image.Image, diameter: int) -> Image.Image:
    """Crop NBA headshot (1040×760) to a circle around the face."""
    w, h  = img.size
    radius = int(min(w, h) * 0.50)
    lcx, lcy = w // 2, int(h * 0.33)
    l = max(0, lcx - radius)
    t = max(0, lcy - radius)
    sq = img.crop((l, t, min(w, l + radius * 2), min(h, t + radius * 2))).convert("RGBA")
    sq = sq.resize((diameter, diameter), Image.LANCZOS)
    mask = Image.new("L", (diameter, diameter), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, diameter - 1, diameter - 1], fill=255)
    out = Image.new("RGBA", (diameter, diameter), (0, 0, 0, 0))
    out.paste(sq, mask=mask)
    return out


def draw_border(draw: ImageDraw.ImageDraw, w: int, h: int):
    """Gold rounded outer border + thinner inner border."""
    for i in range(3):
        draw.rounded_rectangle(
            [i, i, w - 1 - i, h - 1 - i],
            radius=22 - i, outline=GOLD, width=1
        )
    # Thin inner border
    m = 10
    draw.rounded_rectangle(
        [m, m, w - m, h - m],
        radius=14, outline=GOLD_DIM, width=1
    )


def draw_corners(draw: ImageDraw.ImageDraw, w: int, h: int):
    """
    Small corner ornaments: a filled gold diamond + two short arms
    just inside each corner of the frame.
    """
    margin = 17
    arm    = 22
    lw     = 2
    for (x, y, sx, sy) in [
        (margin,     margin,     +1, +1),
        (w - margin, margin,     -1, +1),
        (margin,     h - margin, +1, -1),
        (w - margin, h - margin, -1, -1),
    ]:
        draw.line([(x, y), (x + sx * arm, y)],          fill=GOLD, width=lw)
        draw.line([(x, y), (x, y + sy * arm)],          fill=GOLD, width=lw)
        r = 4
        draw.ellipse([x - r, y - r, x + r, y + r],      fill=GOLD)
        # tiny diamond tip
        d = 7
        pts = [(x + sx * (arm + d), y),
               (x + sx * (arm + d // 2), y - d // 2),
               (x + sx * (arm + d // 2), y + d // 2)]
        draw.polygon(pts, fill=GOLD_DIM)


def triangle(draw: ImageDraw.ImageDraw, tip_x: int, tip_y: int,
             direction: str, size: int = 9, color=BTN_BD):
    """Filled triangle arrow."""
    if direction == "left":
        pts = [(tip_x, tip_y),
               (tip_x + size, tip_y - size // 2),
               (tip_x + size, tip_y + size // 2)]
    else:
        pts = [(tip_x, tip_y),
               (tip_x - size, tip_y - size // 2),
               (tip_x - size, tip_y + size // 2)]
    draw.polygon(pts, fill=color)


def prop_button(draw: ImageDraw.ImageDraw, label: str, line: str, odds: str,
                x: int, y: int, w: int, h: int, side: str):
    """
    Pill-shaped UNDER/OVER button.
      label  — "UNDER" or "OVER"
      line   — e.g. "2.5"
      odds   — e.g. "-125"
      side   — "left" (arrow on left) or "right" (arrow on right)
    """
    r = h // 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=r, fill=BTN_BG)
    draw.rounded_rectangle([x, y, x + w, y + h], radius=r, outline=BTN_BD, width=2)

    mid_y     = y + h // 2
    arrow_pad = 16
    if side == "left":
        triangle(draw, x + arrow_pad, mid_y, "left")
    else:
        triangle(draw, x + w - arrow_pad, mid_y, "right")

    lf   = sans(21)
    df   = sans(18)
    det  = f"{line} @ {odds}"
    lb   = draw.textbbox((0, 0), label, font=lf)
    db   = draw.textbbox((0, 0), det,   font=df)
    tcx  = x + w // 2
    draw.text((tcx - (lb[2] - lb[0]) // 2, y + 8),  label, font=lf, fill=TEXT_DARK)
    draw.text((tcx - (db[2] - db[0]) // 2, y + 30), det,   font=df, fill=(55, 62, 80))


def game_button(draw: ImageDraw.ImageDraw, team_short: str, ml: str,
                x: int, y: int, w: int, h: int):
    """Pick-winner button for game cards."""
    r = 12
    draw.rounded_rectangle([x, y, x + w, y + h], radius=r, fill=BTN_BG)
    draw.rounded_rectangle([x, y, x + w, y + h], radius=r, outline=BTN_BD, width=2)
    tf  = sans(24)
    mf  = sans(30)
    tb  = draw.textbbox((0, 0), team_short, font=tf)
    mb  = draw.textbbox((0, 0), ml,         font=mf)
    tcx = x + w // 2
    ml_color = (40, 130, 70) if ml.startswith("+") else (150, 40, 40)
    draw.text((tcx - (tb[2] - tb[0]) // 2, y + 8),  team_short, font=tf, fill=TEXT_DARK)
    draw.text((tcx - (mb[2] - mb[0]) // 2, y + 33), ml,         font=mf, fill=ml_color)


# ── Card renderers ────────────────────────────────────────────────

def draw_prop_card(data: dict) -> Image.Image:
    img  = Image.new("RGBA", (CARD_W, PROP_H), BG_CARD)
    draw = ImageDraw.Draw(img)

    pid      = data.get("PLAYER_ID", "")
    abbr     = data.get("TEAM_ABBR", "").lower()
    opp      = data.get("OPPONENT_ABBR", "")
    name     = data.get("PLAYER", "Unknown Player")
    stat     = data.get("STAT", "")
    line     = data.get("LINE", "—")
    over     = data.get("OVER",  "+100")
    under    = data.get("UNDER", "-100")
    game_date = data.get("DATE", _date.today().strftime("%b %d, %Y").upper())

    # Strip % from line for button display (keep in data["LINE"] for label)
    line_val = line.rstrip("%")

    # ── Team logo ──────────────────────────────────────────────────
    if abbr:
        logo = fetch_logo(abbr)
        if logo:
            paste_logo(img, logo, CARD_W // 2, 148, size=220, opacity=0.68)

    # ── Circular headshot ──────────────────────────────────────────
    if pid:
        shot = fetch_headshot(pid)
        if shot:
            circle = circle_headshot(shot, diameter=188)
            img.paste(circle, (CARD_W // 2 - 94, 54), circle)

    # ── Bottom panel (light grey block) ───────────────────────────
    panel_y = 458
    draw.rectangle([0, panel_y, CARD_W, PROP_H], fill=BG_BOTTOM)

    # ── Footer ────────────────────────────────────────────────────
    footer_y = 590
    draw.rectangle([0, footer_y, CARD_W, PROP_H], fill=BG_FOOTER)

    # ── Gold border + corners (drawn last so they sit on top) ─────
    draw_border(draw, CARD_W, PROP_H)
    draw_corners(draw, CARD_W, PROP_H)

    # ── Player name ───────────────────────────────────────────────
    cx(draw, name, serif(40), y=300, color=TEXT_CARD)

    # ── Stat label ────────────────────────────────────────────────
    cx(draw, stat, serif(28), y=348, color=TEXT_DIM)

    # ── Line value (large) ────────────────────────────────────────
    cx(draw, line, serif(92), y=368, color=TEXT_CARD)

    # ── UNDER / OVER buttons ──────────────────────────────────────
    bw, bh = 196, 54
    gap    = 14
    bx1    = (CARD_W - bw * 2 - gap) // 2
    bx2    = bx1 + bw + gap
    by     = panel_y + (footer_y - panel_y - bh) // 2

    prop_button(draw, "UNDER", line_val, under, bx1, by, bw, bh, side="left")
    prop_button(draw, "OVER",  line_val, over,  bx2, by, bw, bh, side="right")

    # ── Footer content ────────────────────────────────────────────
    fy_mid = footer_y + (PROP_H - footer_y) // 2 - 10

    # Player's team logo on the far left
    logo_x = 30
    if abbr:
        logo = fetch_logo(abbr)
        if logo:
            paste_logo(img, logo, logo_x, fy_mid + 10, size=36, opacity=1.0)

    # "vs. OPP" with opponent logo if available
    vs_x = logo_x + 22
    if opp:
        opp_logo = fetch_logo(opp.lower())
        if opp_logo:
            paste_logo(img, opp_logo, vs_x + 14, fy_mid + 10, size=28, opacity=1.0)
            vs_x += 32

    opp_text  = f"vs. {opp.upper()}" if opp else ""
    date_text = f"DATE: {game_date}"
    draw.text((vs_x + 4, fy_mid + 2), opp_text,  font=sans(22), fill=TEXT_CARD)
    db = draw.textbbox((0, 0), date_text, font=sans(20))
    draw.text((CARD_W - 18 - (db[2] - db[0]), fy_mid + 4),
              date_text, font=sans(20), fill=TEXT_DIM)

    return img.convert("RGB")


def draw_game_card(data: dict) -> Image.Image:
    img  = Image.new("RGBA", (CARD_W, GAME_H), BG_CARD)
    draw = ImageDraw.Draw(img)

    away      = data.get("AWAY", "Away")
    home      = data.get("HOME", "Home")
    away_abbr = data.get("AWAY_ABBR", "").lower()
    home_abbr = data.get("HOME_ABBR", "").lower()
    away_ml   = data.get("AWAY_ML", "N/A")
    home_ml   = data.get("HOME_ML", "N/A")
    game_date = data.get("DATE", _date.today().strftime("%b %d, %Y").upper())

    # ── Team logos ────────────────────────────────────────────────
    if away_abbr:
        logo = fetch_logo(away_abbr)
        if logo:
            paste_logo(img, logo, 122, 138, size=178, opacity=0.88)
    if home_abbr:
        logo = fetch_logo(home_abbr)
        if logo:
            paste_logo(img, logo, 358, 138, size=178, opacity=0.88)

    # Vertical divider + VS
    draw.line([(CARD_W // 2, 30), (CARD_W // 2, 248)], fill=GOLD_DIM, width=1)
    cx(draw, "VS", serif(38), y=110, color=TEXT_DIM)

    # Team short names under logos
    away_short = away.split()[-1].upper()
    home_short = home.split()[-1].upper()
    tf = sans(26)
    atb = draw.textbbox((0, 0), away_short, font=tf)
    htb = draw.textbbox((0, 0), home_short, font=tf)
    draw.text((122 - (atb[2] - atb[0]) // 2, 250), away_short, font=tf, fill=TEXT_CARD)
    draw.text((358 - (htb[2] - htb[0]) // 2, 250), home_short, font=tf, fill=TEXT_CARD)

    # ── Bottom panel ──────────────────────────────────────────────
    panel_y  = 292
    footer_y = 468
    draw.rectangle([0, panel_y, CARD_W, GAME_H], fill=BG_BOTTOM)
    draw.rectangle([0, footer_y, CARD_W, GAME_H], fill=BG_FOOTER)

    # ── Gold border + corners ─────────────────────────────────────
    draw_border(draw, CARD_W, GAME_H)
    draw_corners(draw, CARD_W, GAME_H)

    # "PICK THE WINNER"
    cx(draw, "PICK THE WINNER", sans(26), y=panel_y + 10, color=TEXT_DARK)

    # Moneyline buttons
    bw, bh = 188, 72
    gap    = 14
    bx1    = (CARD_W - bw * 2 - gap) // 2
    bx2    = bx1 + bw + gap
    by     = panel_y + 44

    game_button(draw, away_short, away_ml, bx1, by, bw, bh)
    game_button(draw, home_short, home_ml, bx2, by, bw, bh)

    # ── Footer ────────────────────────────────────────────────────
    fy_mid = footer_y + (GAME_H - footer_y) // 2 - 10

    # Both logos small in footer
    if away_abbr:
        logo = fetch_logo(away_abbr)
        if logo:
            paste_logo(img, logo, 28, fy_mid + 10, size=30, opacity=1.0)
    if home_abbr:
        logo = fetch_logo(home_abbr)
        if logo:
            paste_logo(img, logo, 64, fy_mid + 10, size=30, opacity=1.0)

    matchup = f"{away_abbr.upper()} @ {home_abbr.upper()}"
    draw.text((85, fy_mid + 2), matchup, font=sans(22), fill=TEXT_CARD)

    db = draw.textbbox((0, 0), f"DATE: {game_date}", font=sans(20))
    draw.text((CARD_W - 18 - (db[2] - db[0]), fy_mid + 4),
              f"DATE: {game_date}", font=sans(20), fill=TEXT_DIM)

    return img.convert("RGB")


# ── Parser + main ─────────────────────────────────────────────────

def parse_card(path: str) -> dict:
    data = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if ": " in line:
                k, v = line.split(": ", 1)
                data[k] = v
    return data


def main():
    os.makedirs(CARDS_DIR, exist_ok=True)

    files = sorted(
        [f for f in os.listdir(CARDS_DIR) if f.startswith("Card") and f.endswith(".txt")],
        key=lambda f: int(f.replace("Card", "").replace(".txt", ""))
    )

    if not files:
        print("No card files found in Cards/ — run generate_cards.py first.")
        return

    print(f"Drawing {len(files)} card(s)...\n")

    for fname in files:
        data  = parse_card(os.path.join(CARDS_DIR, fname))
        num   = fname.replace("Card", "").replace(".txt", "")
        ctype = data.get("TYPE")

        if ctype == "PROP":
            img = draw_prop_card(data)
            print(f"  PROP  {num}: {data.get('PLAYER')} — {data.get('STAT')} {data.get('LINE')}")
        elif ctype == "GAME":
            img = draw_game_card(data)
            print(f"  GAME  {num}: {data.get('AWAY')} @ {data.get('HOME')}")
        else:
            print(f"  Skip  {num}: unknown TYPE '{ctype}'")
            continue

        img.save(os.path.join(CARDS_DIR, f"Card{num}.png"), "PNG")

    print(f"\nDone — images saved to '{CARDS_DIR}/'")


if __name__ == "__main__":
    main()
