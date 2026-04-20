"""
font_utils.py
-------------
Downloads and caches Bebas Neue (NBA-style condensed display font) on first run.
Both nba_scoreboard.py and nba_boxscore.py import get_font() from here.
"""

import os
import re
import requests
from PIL import ImageFont

_FONT_DIR  = os.path.join(os.path.dirname(__file__), "fonts")
_FONT_PATH = os.path.join(_FONT_DIR, "BebasNeue-Regular.ttf")

# Google Fonts serves TTF when an old IE user-agent is sent
_GFONTS_CSS_URL = "https://fonts.googleapis.com/css?family=Bebas+Neue"
_OLD_UA = "Mozilla/4.0 (compatible; MSIE 6.0; Windows NT 5.1)"


def _download_bebas_neue() -> bool:
    """Fetch Bebas Neue TTF from Google Fonts and save to fonts/."""
    os.makedirs(_FONT_DIR, exist_ok=True)
    try:
        css = requests.get(_GFONTS_CSS_URL, headers={"User-Agent": _OLD_UA}, timeout=10).text
        match = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.ttf)\)", css)
        if not match:
            return False
        font_data = requests.get(match.group(1), timeout=10).content
        with open(_FONT_PATH, "wb") as f:
            f.write(font_data)
        print(f"Downloaded Bebas Neue → {_FONT_PATH}")
        return True
    except Exception as e:
        print(f"Warning: could not download Bebas Neue: {e}")
        return False


def _ensure_font() -> bool:
    if os.path.exists(_FONT_PATH):
        return True
    return _download_bebas_neue()


def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """
    Return Bebas Neue at the requested size.
    Bebas Neue is a single-weight display font — bold=True bumps the size
    slightly to compensate (it already renders heavy).
    Falls back to system Arial/DejaVu if the download fails.
    """
    if _ensure_font():
        try:
            actual_size = int(size * 1.08) if bold else size
            return ImageFont.truetype(_FONT_PATH, actual_size)
        except Exception:
            pass

    # System font fallback
    system_bold = ["C:/Windows/Fonts/arialbd.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                   "/System/Library/Fonts/Helvetica.ttc"]
    system_reg  = ["C:/Windows/Fonts/arial.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/System/Library/Fonts/Helvetica.ttc"]
    for path in (system_bold if bold else system_reg):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()
