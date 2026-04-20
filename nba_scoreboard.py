"""
nba_scoreboard.py
-----------------
Fetches today's NBA games from ESPN's unofficial API and renders a clean
scoreboard image (PNG) — team logos, one-word team names, scores, and
game status (live quarter/time, Final, or tip-off time).

Requirements:
    pip install pillow requests

Usage:
    python nba_scoreboard.py
    → saves scoreboard.png in the current directory

For Discord bot usage, call generate_scoreboard() and send the returned
file path as a discord.File attachment.
"""

import requests
import io
import os
from datetime import datetime, timezone, timedelta
from PIL import Image, ImageDraw, ImageFont
from font_utils import get_font

MORNING_CUTOFF_HOUR = 9  # show previous day's scores before this hour (local time)

# ─── CONFIG ──────────────────────────────────────────────────────────────────

CARD_W       = 720       # total image width
ROW_H        = 110       # height per game row
PADDING      = 18        # inner padding
LOGO_SIZE    = 72        # logo square size
BG_COLOR     = (15, 15, 20)
CARD_COLOR   = (28, 30, 38)
BORDER_COLOR = (50, 55, 70)
TEXT_PRIMARY  = (240, 240, 245)
TEXT_SECONDARY = (140, 145, 160)
WIN_COLOR    = (255, 255, 255)
LOSE_COLOR   = (120, 125, 140)
LIVE_COLOR   = (255, 75, 75)
FINAL_COLOR  = (140, 145, 160)
SCHED_COLOR  = (100, 200, 255)
ACCENT      = (255, 75, 75)

OUTPUT_PATH = "scoreboard.png"

# One-word short names keyed by ESPN team abbreviation
SHORT_NAMES = {
    "ATL": "Hawks",    "BOS": "Celtics",   "BKN": "Nets",
    "CHA": "Hornets",  "CHI": "Bulls",     "CLE": "Cavs",
    "DAL": "Mavs",     "DEN": "Nuggets",   "DET": "Pistons",
    "GSW": "Warriors", "HOU": "Rockets",   "IND": "Pacers",
    "LAC": "Clippers", "LAL": "Lakers",    "MEM": "Grizzlies",
    "MIA": "Heat",     "MIL": "Bucks",     "MIN": "Wolves",
    "NOP": "Pelicans", "NYK": "Knicks",    "OKC": "Thunder",
    "ORL": "Magic",    "PHI": "Sixers",    "PHX": "Suns",
    "POR": "Blazers",  "SAC": "Kings",     "SAS": "Spurs",
    "TOR": "Raptors",  "UTA": "Jazz",      "WAS": "Wizards",
}

# ─── DATA FETCHING ────────────────────────────────────────────────────────────

def _score_date() -> tuple[datetime, bool]:
    """
    Return (date_to_fetch, is_yesterday).
    Before MORNING_CUTOFF_HOUR local time, return yesterday so the previous
    night's final scores are shown instead of today's upcoming games.
    """
    now = datetime.now()
    if now.hour < MORNING_CUTOFF_HOUR:
        return now - timedelta(days=1), True
    return now, False


def fetch_games():
    """Fetch NBA scoreboard from ESPN's unofficial API."""
    date, is_yesterday = _score_date()
    date_str = date.strftime("%Y%m%d")
    url = (
        "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
        f"?dates={date_str}"
    )
    resp = requests.get(url, timeout=10)
    resp.raise_for_status()
    data = resp.json()

    games = []
    for event in data.get("events", []):
        comp   = event["competitions"][0]
        status = event["status"]
        state  = status["type"]["state"]        # "pre", "in", "post"
        detail = status["type"]["shortDetail"]  # e.g. "4:56 - 4th Quarter", "Final", "7:30 PM ET"

        teams_raw = {t["team"]["abbreviation"]: t for t in comp["competitors"]}

        teams = []
        for abbr, t in teams_raw.items():
            teams.append({
                "abbr":    abbr,
                "name":    SHORT_NAMES.get(abbr, abbr),
                "score":   int(t.get("score", 0)),
                "winner":  t.get("winner", False),
                "logo_url": t["team"]["logo"],
            })

        # Determine status label
        if state == "post":
            status_text  = "FINAL"
            status_color = FINAL_COLOR
        elif state == "in":
            # detail is like "4:56 - 4th Quarter" — compact it
            status_text  = _compact_live(detail)
            status_color = LIVE_COLOR
        else:
            # Pre-game: parse tip-off time to local-ish display
            status_text  = _format_tipoff(detail)
            status_color = SCHED_COLOR

        games.append({
            "teams":        teams,          # list of 2 dicts
            "state":        state,
            "status_text":  status_text,
            "status_color": status_color,
        })

    return games, date, is_yesterday


def _compact_live(detail: str) -> str:
    """Turn '4:56 - 4th Quarter' → 'Q4 4:56'."""
    try:
        time_part, period_part = detail.split(" - ")
        q = period_part.strip().replace("th Quarter", "").replace("st Quarter", "") \
                               .replace("nd Quarter", "").replace("rd Quarter", "") \
                               .replace("Quarter", "").replace("Halftime", "HT") \
                               .strip()
        if "HT" in period_part or "Half" in period_part:
            return "HALFTIME"
        return f"Q{q} {time_part.strip()}"
    except Exception:
        return detail[:14]


def _format_tipoff(detail: str) -> str:
    """Convert ESPN tip-off time from ET to CST and strip the date portion."""
    import re
    # Extract the time regardless of surrounding date text, e.g.:
    # "7:30 PM ET", "Sun, Apr 20 · 7:30 PM ET", "April 20, 2025, 8:00 PM EST"
    match = re.search(r"(\d{1,2}:\d{2}\s*[AP]M)", detail, re.IGNORECASE)
    if not match:
        return detail
    try:
        t = datetime.strptime(match.group(1).strip(), "%I:%M %p")
        t_cst = t - timedelta(hours=1)
        return t_cst.strftime("%I:%M %p").lstrip("0") + " CST"
    except Exception:
        return detail


# ─── IMAGE HELPERS ────────────────────────────────────────────────────────────

def fetch_logo(url: str, size: int) -> Image.Image:
    """Download a team logo and return a resized RGBA image."""
    try:
        resp = requests.get(url, timeout=6)
        img  = Image.open(io.BytesIO(resp.content)).convert("RGBA")
        img  = img.resize((size, size), Image.LANCZOS)
        return img
    except Exception:
        # Fallback: grey square
        fallback = Image.new("RGBA", (size, size), (60, 60, 70, 255))
        return fallback




def draw_rounded_rect(draw, xy, radius, fill, outline=None, outline_width=1):
    """Draw a rounded rectangle on a Draw object."""
    x0, y0, x1, y1 = xy
    draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill,
                            outline=outline, width=outline_width)


# ─── SCOREBOARD RENDERER ──────────────────────────────────────────────────────

def generate_scoreboard(output_path: str = OUTPUT_PATH) -> str:
    """
    Fetch games and render the scoreboard image.
    Returns the path to the saved PNG.
    """
    games, score_date, is_yesterday = fetch_games()
    if not games:
        print("No games found.")
        return None

    BANNER_H = 28 if is_yesterday else 0
    img_h    = BANNER_H + len(games) * (ROW_H + 8) + 16
    img      = Image.new("RGB", (CARD_W, img_h), BG_COLOR)
    draw     = ImageDraw.Draw(img)

    font_team   = get_font(20, bold=True)
    font_score  = get_font(32, bold=True)
    font_status = get_font(13, bold=True)
    font_dash   = get_font(22, bold=False)
    font_banner = get_font(12)

    # ── "Yesterday's scores" banner ──────────────────────────────────────────
    if is_yesterday:
        label = f"Yesterday · {score_date.strftime('%A, %B %d').replace(' 0', ' ')}"
        draw.rectangle([0, 0, CARD_W, BANNER_H], fill=(35, 30, 15))
        draw.text((CARD_W // 2, BANNER_H // 2), label,
                  font=font_banner, fill=(200, 160, 60), anchor="mm")

    # ── Game rows ────────────────────────────────────────────────────────────
    y = BANNER_H + 8

    for game in games:
        rx0, ry0 = PADDING, y
        rx1, ry1 = CARD_W - PADDING, y + ROW_H
        draw_rounded_rect(draw, (rx0, ry0, rx1, ry1), radius=10,
                          fill=CARD_COLOR, outline=BORDER_COLOR, outline_width=1)

        away = game["teams"][0]   # ESPN always puts away first
        home = game["teams"][1]

        center_x = CARD_W // 2
        row_mid   = y + ROW_H // 2

        # ── Status badge (center top) ────────────────────────────────────────
        status_text  = game["status_text"]
        status_color = game["status_color"]
        sw = draw.textlength(status_text, font=font_status)
        badge_pad = 8
        bx0 = center_x - sw / 2 - badge_pad
        bx1 = center_x + sw / 2 + badge_pad
        by0 = y + 10
        by1 = y + 30
        draw_rounded_rect(draw, (bx0, by0, bx1, by1), radius=6,
                          fill=(int(status_color[0] * 0.15),
                                int(status_color[1] * 0.15),
                                int(status_color[2] * 0.15)))
        draw.text((center_x, (by0 + by1) / 2), status_text,
                  font=font_status, fill=status_color, anchor="mm")

        # ── Score / dash (center bottom) ────────────────────────────────────
        score_y = row_mid + 16

        if game["state"] != "pre":
            away_score = str(away["score"])
            home_score = str(home["score"])

            # Color: winner bright, loser dim
            if game["state"] == "post":
                away_col = WIN_COLOR if away["winner"] else LOSE_COLOR
                home_col = WIN_COLOR if home["winner"] else LOSE_COLOR
            else:
                away_col = home_col = TEXT_PRIMARY

            dash_w = draw.textlength(" - ", font=font_dash)
            away_w = draw.textlength(away_score, font=font_score)
            home_w = draw.textlength(home_score, font=font_score)

            total_w = away_w + dash_w + home_w
            sx = center_x - total_w / 2

            draw.text((sx, score_y), away_score, font=font_score, fill=away_col, anchor="la")
            sx += away_w
            draw.text((sx, score_y), " - ", font=font_dash, fill=TEXT_SECONDARY, anchor="la")
            sx += dash_w
            draw.text((sx, score_y), home_score, font=font_score, fill=home_col, anchor="la")
        else:
            # Pre-game — show VS
            draw.text((center_x, score_y), "VS", font=font_score,
                      fill=TEXT_SECONDARY, anchor="mm")

        # ── Away team (left side) ────────────────────────────────────────────
        logo_away = fetch_logo(away["logo_url"], LOGO_SIZE)
        lx = rx0 + PADDING
        ly = row_mid - LOGO_SIZE // 2
        img.paste(logo_away, (lx, ly), logo_away)

        name_x = lx + LOGO_SIZE + 10
        draw.text((name_x, row_mid - 4), away["name"],
                  font=font_team, fill=TEXT_PRIMARY, anchor="lm")

        # ── Home team (right side) ───────────────────────────────────────────
        logo_home = fetch_logo(home["logo_url"], LOGO_SIZE)
        lx_home = rx1 - PADDING - LOGO_SIZE
        img.paste(logo_home, (lx_home, ly), logo_home)

        name_x_home = lx_home - 10
        draw.text((name_x_home, row_mid - 4), home["name"],
                  font=font_team, fill=TEXT_PRIMARY, anchor="rm")

        y += ROW_H + 8

    img.save(output_path, "PNG")
    print(f"Saved scoreboard → {output_path}")
    return output_path


# ─── DISCORD BOT INTEGRATION STUB ─────────────────────────────────────────────
#
# In your bot file:
#
#   import discord
#   from discord.ext import commands
#   from nba_scoreboard import generate_scoreboard
#
#   @bot.tree.command(name="scores", description="Today's NBA scores")
#   async def scores(interaction: discord.Interaction):
#       await interaction.response.defer()
#       path = generate_scoreboard()
#       await interaction.followup.send(file=discord.File(path, filename="scoreboard.png"))
#

if __name__ == "__main__":
    generate_scoreboard()
