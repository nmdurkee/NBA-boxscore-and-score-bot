"""
nba_boxscore.py
---------------
Looks up a player by name, finds their most recent game stats, then
renders a Pro Dashboard box score card — headshot with radial vignette,
primary stat bar, and three modular stat tiles (Shooting / Impact / Misc).

Requirements:
    pip install pillow requests nba_api

Usage:
    python nba_boxscore.py "Kyrie Irving"
    → saves boxscore_<player>.png

For Discord bot:
    /boxscore <player name>  →  renders and sends the image
"""

import sys
import os
import io
import requests
from PIL import Image, ImageDraw, ImageFont
from font_utils import get_font
from nba_api.stats.static import players
from nba_api.stats.endpoints import playergamelog, commonplayerinfo
import time

# ─── CONFIG ──────────────────────────────────────────────────────────────────

CARD_W    = 800
CARD_H    = 400
PHOTO_W   = 215
OUTPUT_DIR = "."

CURRENT_SEASON = "2024-25"

# Pro Dashboard palette
BG_DARK   = (2, 6, 23)        # #020617 deep slate
TILE_BG   = (15, 23, 42)      # slate-900
TILE_BD   = (30, 41, 59)      # slate-800
ACCENT    = (56, 189, 248)    # #38BDF8 sky blue
PM_POS    = (50, 210, 110)    # green for positive +/-
PM_NEG    = (248, 100, 100)   # red for negative +/-
MISC_ACC  = (99, 179, 237)    # slightly softer blue for misc tile
WHITE     = (240, 242, 248)
SLATE_4   = (148, 163, 184)   # labels
TRACK_BG  = (20, 38, 60)      # progress bar track

HEADSHOT_URL  = "https://cdn.nba.com/headshots/nba/latest/1040x760/{player_id}.png"
ESPN_LOGO_URL = "https://a.espncdn.com/i/teamlogos/nba/500/{abbr}.png"

TEAM_ESPN_ABBR = {
    "Atlanta Hawks": "atl",       "Boston Celtics": "bos",
    "Brooklyn Nets": "bkn",       "Charlotte Hornets": "cha",
    "Chicago Bulls": "chi",       "Cleveland Cavaliers": "cle",
    "Dallas Mavericks": "dal",    "Denver Nuggets": "den",
    "Detroit Pistons": "det",     "Golden State Warriors": "gs",
    "Houston Rockets": "hou",     "Indiana Pacers": "ind",
    "LA Clippers": "lac",         "Los Angeles Lakers": "lal",
    "Memphis Grizzlies": "mem",   "Miami Heat": "mia",
    "Milwaukee Bucks": "mil",     "Minnesota Timberwolves": "min",
    "New Orleans Pelicans": "no", "New York Knicks": "ny",
    "Oklahoma City Thunder": "okc","Orlando Magic": "orl",
    "Philadelphia 76ers": "phi",  "Phoenix Suns": "phx",
    "Portland Trail Blazers": "por","Sacramento Kings": "sac",
    "San Antonio Spurs": "sa",    "Toronto Raptors": "tor",
    "Utah Jazz": "utah",          "Washington Wizards": "wsh",
}

# ─── DATA FETCHING ────────────────────────────────────────────────────────────

def find_player(name: str) -> dict:
    name_lower = name.lower().strip()
    all_players = players.get_players()
    for p in all_players:
        if p["full_name"].lower() == name_lower:
            return p
    matches = [p for p in all_players if name_lower in p["full_name"].lower()]
    if not matches:
        raise ValueError(f"No player found matching '{name}'")
    if len(matches) == 1:
        return matches[0]
    active = [p for p in matches if p["is_active"]]
    return active[0] if active else matches[0]


def fetch_last_game(player_id: int) -> dict:
    time.sleep(0.6)
    log = playergamelog.PlayerGameLog(player_id=player_id, season=CURRENT_SEASON)
    df  = log.get_data_frames()[0]
    if df.empty:
        raise ValueError("No games found for this player this season.")

    row = df.iloc[0]

    def pct(val):
        try:
            return f"{float(val)*100:.1f}%"
        except Exception:
            return "—"

    def ts_pct(pts, fga, fta):
        try:
            denom = 2 * (float(fga) + 0.44 * float(fta))
            return f"{(float(pts) / denom * 100):.1f}%" if denom > 0 else "—"
        except Exception:
            return "—"

    return {
        "matchup":    str(row["MATCHUP"]),
        "game_date":  str(row["GAME_DATE"]),
        "wl":         str(row["WL"]),
        "min":        str(row["MIN"]),
        "pts":        int(row["PTS"]),
        "reb":        int(row["REB"]),
        "ast":        int(row["AST"]),
        "stl":        int(row["STL"]),
        "blk":        int(row["BLK"]),
        "plus_minus": int(row["PLUS_MINUS"]),
        "fg_made":    int(row["FGM"]),
        "fg_att":     int(row["FGA"]),
        "fg_pct":     pct(row["FG_PCT"]),
        "fg3_made":   int(row["FG3M"]),
        "fg3_att":    int(row["FG3A"]),
        "fg3_pct":    pct(row["FG3_PCT"]),
        "ft_made":    int(row["FTM"]),
        "ft_att":     int(row["FTA"]),
        "ft_pct":     pct(row["FT_PCT"]),
        "tov":        int(row["TOV"]),
        "pf":         int(row["PF"]),
        "ts_pct":     ts_pct(row["PTS"], row["FGA"], row["FTA"]),
    }


def fetch_player_info(player_id: int) -> dict:
    time.sleep(0.6)
    info = commonplayerinfo.CommonPlayerInfo(player_id=player_id)
    df   = info.get_data_frames()[0].iloc[0]
    return {
        "team_name": str(df["TEAM_NAME"]),
        "team_city": str(df["TEAM_CITY"]),
        "jersey":    str(df["JERSEY"]),
        "position":  str(df["POSITION"]),
    }


# ─── IMAGE HELPERS ────────────────────────────────────────────────────────────

def fetch_image_url(url: str) -> Image.Image | None:
    try:
        r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 200:
            return Image.open(io.BytesIO(r.content)).convert("RGBA")
    except Exception:
        pass
    return None


def fetch_headshot(player_id: int) -> Image.Image | None:
    return fetch_image_url(HEADSHOT_URL.format(player_id=player_id))


def fetch_team_logo(team_name: str) -> Image.Image | None:
    abbr = TEAM_ESPN_ABBR.get(team_name, "")
    if not abbr:
        return None
    return fetch_image_url(ESPN_LOGO_URL.format(abbr=abbr))


def _get_mono_font(size: int) -> ImageFont.FreeTypeFont:
    for path in [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/cour.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return get_font(size)


def _pct_frac(pct_str: str) -> float:
    try:
        return max(0.0, min(1.0, float(pct_str.replace("%", "")) / 100))
    except Exception:
        return 0.0


def _draw_progress(draw, x, y, w, h, frac, track=TRACK_BG, fill=ACCENT):
    r = h // 2
    draw.rounded_rectangle([x, y, x + w, y + h], radius=r, fill=track)
    fw = max(h, int(w * frac))
    draw.rounded_rectangle([x, y, x + fw, y + h], radius=r, fill=fill)


# ─── BOX SCORE RENDERER ──────────────────────────────────────────────────────

def generate_boxscore(player_name: str, output_dir: str = OUTPUT_DIR) -> str:
    """Build the Pro Dashboard box score card. Returns path to saved PNG."""
    print(f"Looking up '{player_name}'...")
    player = find_player(player_name)
    pid    = player["id"]
    pname  = player["full_name"]
    print(f"  Found: {pname} (ID {pid})")

    info  = fetch_player_info(pid)
    stats = fetch_last_game(pid)
    team  = f"{info['team_city']} {info['team_name']}"

    headshot = fetch_headshot(pid)
    logo     = fetch_team_logo(team)

    # ── Canvas ───────────────────────────────────────────────────────────────
    RX   = PHOTO_W + 18   # right panel x-start
    RP_W = CARD_W - RX - 15

    img = Image.new("RGB", (CARD_W, CARD_H), BG_DARK)

    # ── Team logo background (faded, centered in photo area) ─────────────────
    if logo:
        logo_size = int(PHOTO_W * 1.1)
        logo_bg   = logo.copy().resize((logo_size, logo_size), Image.LANCZOS)
        r, g, b, a = logo_bg.split()
        a = a.point(lambda v: int(v * 0.18))
        logo_bg.putalpha(a)
        lx = (PHOTO_W - logo_size) // 2
        ly = (CARD_H  - logo_size) // 2
        img.paste(logo_bg, (lx, ly), logo_bg)

    # ── Headshot ─────────────────────────────────────────────────────────────
    if headshot:
        hs_ratio = headshot.width / headshot.height
        hs_w     = int(CARD_H * hs_ratio)
        headshot = headshot.resize((hs_w, CARD_H), Image.LANCZOS)
        left     = max(0, (hs_w - PHOTO_W) // 2)
        headshot = headshot.crop((left, 0, left + PHOTO_W, CARD_H))
        img.paste(headshot, (0, 0), headshot)
    else:
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, PHOTO_W, CARD_H], fill=(20, 26, 42))

    # ── Vignette: radial fade photo into background ───────────────────────────
    vignette = Image.new("RGBA", (CARD_W, CARD_H), (0, 0, 0, 0))
    vd       = ImageDraw.Draw(vignette)
    fade_s   = int(PHOTO_W * 0.20)
    fade_e   = PHOTO_W + 24
    for x in range(fade_s, fade_e):
        t = (x - fade_s) / (fade_e - fade_s)
        vd.line([(x, 0), (x, CARD_H)], fill=(*BG_DARK, int(255 * t ** 1.5)))
    img = Image.alpha_composite(img.convert("RGBA"), vignette).convert("RGB")
    draw = ImageDraw.Draw(img)

    # ── Fonts ─────────────────────────────────────────────────────────────────
    fn_name  = get_font(26, bold=True)
    fn_sub   = get_font(11)
    fn_mono  = _get_mono_font(11)
    fn_big   = get_font(44, bold=True)
    fn_blbl  = get_font(10)
    fn_tit   = get_font(10, bold=True)
    fn_val   = get_font(13, bold=True)
    fn_lbl   = get_font(10)
    fn_pm    = get_font(36, bold=True)
    fn_misc  = get_font(22, bold=True)

    # ── Player name ──────────────────────────────────────────────────────────
    draw.text((RX, 15), pname.upper(), font=fn_name, fill=WHITE)
    draw.text((RX, 47), f"{team}  ·  {info['position']}  ·  #{info['jersey']}",
              font=fn_sub, fill=SLATE_4)

    # Game context line (mono): date · matchup · W/L
    wl      = stats.get("wl", "")
    wl_col  = ACCENT if wl == "W" else ACCENT_L
    ctx     = f"{stats['game_date']}  ·  {stats['matchup']}"
    draw.text((RX, 62), ctx, font=fn_mono, fill=SLATE_4)
    if wl:
        ctx_w = draw.textlength(ctx, font=fn_mono)
        draw.text((RX + ctx_w + 7, 62), wl, font=fn_mono, fill=wl_col)

    # Thin divider
    draw.rectangle([RX, 80, CARD_W - 15, 81], fill=TILE_BD)

    # ── Primary stats bar: PTS / REB / AST / MIN ─────────────────────────────
    primary = [("PTS", str(stats["pts"])), ("REB", str(stats["reb"])),
               ("AST", str(stats["ast"])), ("MIN", stats["min"])]
    seg_w = RP_W // 4
    BAR_Y = 96
    for i, (lbl, val) in enumerate(primary):
        cx = RX + i * seg_w + seg_w // 2
        draw.text((cx, BAR_Y), val, font=fn_big, fill=WHITE, anchor="mt")
        draw.text((cx, BAR_Y + 44), lbl, font=fn_blbl, fill=SLATE_4, anchor="mt")

    # Thin divider
    draw.rectangle([RX, 150, CARD_W - 15, 151], fill=TILE_BD)

    # ── Three stat tiles ──────────────────────────────────────────────────────
    TILE_Y = 158
    TILE_H = CARD_H - TILE_Y - 12
    tile_w = (RP_W - 20) // 3
    gap    = 10

    def tx(i):
        return RX + i * (tile_w + gap)

    def draw_tile_shell(i, accent_color):
        x = tx(i)
        draw.rounded_rectangle([x, TILE_Y, x + tile_w, TILE_Y + TILE_H],
                                radius=6, fill=TILE_BG, outline=TILE_BD, width=1)

    def tile_title(i, label, accent_color):
        draw.text((tx(i) + 8, TILE_Y + 8), label, font=fn_tit, fill=accent_color)

    def stat_row_bar(i, row_y, label, value, frac, bar_color=ACCENT):
        x = tx(i)
        # Label + value
        draw.text((x + 8, row_y), label, font=fn_lbl, fill=SLATE_4)
        draw.text((x + tile_w - 8, row_y), value, font=fn_val, fill=WHITE, anchor="ra")
        # Slim progress bar below text
        _draw_progress(draw, x + 8, row_y + 16, tile_w - 16, 4, frac, fill=bar_color)

    # ── Tile 0: SHOOTING ─────────────────────────────────────────────────────
    draw_tile_shell(0, ACCENT)
    tile_title(0, "SHOOTING", ACCENT)

    ry = TILE_Y + 28
    row_gap = 32
    stat_row_bar(0, ry, "FG",
                 f"{stats['fg_made']}/{stats['fg_att']}  {stats['fg_pct']}",
                 _pct_frac(stats['fg_pct']))
    stat_row_bar(0, ry + row_gap, "3PT",
                 f"{stats['fg3_made']}/{stats['fg3_att']}  {stats['fg3_pct']}",
                 _pct_frac(stats['fg3_pct']))
    stat_row_bar(0, ry + row_gap * 2, "FT",
                 f"{stats['ft_made']}/{stats['ft_att']}  {stats['ft_pct']}",
                 _pct_frac(stats['ft_pct']))

    # ── Tile 1: IMPACT ───────────────────────────────────────────────────────
    pm        = stats["plus_minus"]
    pm_accent = PM_POS if pm >= 0 else PM_NEG
    draw_tile_shell(1, pm_accent)
    tile_title(1, "IMPACT", pm_accent)

    pm_cx = tx(1) + tile_w // 2

    # +/- value — pushed up
    draw.text((pm_cx, TILE_Y + 18), f"{pm:+d}", font=fn_pm, fill=pm_accent, anchor="mt")
    draw.text((pm_cx, TILE_Y + 60), "+/-", font=fn_lbl, fill=SLATE_4, anchor="mt")

    # Thin divider inside tile
    draw.rectangle([tx(1) + 8, TILE_Y + 76, tx(1) + tile_w - 8, TILE_Y + 77], fill=TILE_BD)

    # TS% — bigger, no bar
    fn_ts_val = get_font(20, bold=True)
    draw.text((pm_cx, TILE_Y + 86), "TS%", font=fn_lbl, fill=SLATE_4, anchor="mt")
    draw.text((pm_cx, TILE_Y + 102), stats["ts_pct"], font=fn_ts_val, fill=WHITE, anchor="mt")

    # ── Tile 2: MISC ─────────────────────────────────────────────────────────
    draw_tile_shell(2, MISC_ACC)
    tile_title(2, "PRESENCE", MISC_ACC)

    misc = [("STL", str(stats["stl"])), ("BLK", str(stats["blk"])),
            ("TO",  str(stats["tov"])), ("PF",  str(stats["pf"]))]
    col_w = tile_w // 2
    for idx, (lbl, val) in enumerate(misc):
        col = idx % 2
        row = idx // 2
        mcx = tx(2) + col * col_w + col_w // 2
        mcy = TILE_Y + 32 + row * 54
        draw.text((mcx, mcy), val, font=fn_misc, fill=WHITE, anchor="mt")
        draw.text((mcx, mcy + 26), lbl, font=fn_lbl, fill=SLATE_4, anchor="mt")

    # ── Save ─────────────────────────────────────────────────────────────────
    safe_name = pname.lower().replace(" ", "_")
    out_path  = os.path.join(output_dir, f"boxscore_{safe_name}.png")
    img.save(out_path, "PNG")
    print(f"Saved box score → {out_path}")
    return out_path


# ─── DISCORD BOT INTEGRATION STUB ─────────────────────────────────────────────
#
# In your bot file:
#
#   import discord
#   from discord import app_commands
#   from nba_boxscore import generate_boxscore
#
#   @bot.tree.command(name="boxscore", description="Box score for a player's last game")
#   @app_commands.describe(player="Player name (e.g. Kyrie Irving)")
#   async def boxscore(interaction: discord.Interaction, player: str):
#       await interaction.response.defer()
#       try:
#           path = generate_boxscore(player)
#           safe = player.lower().replace(" ", "_")
#           await interaction.followup.send(
#               file=discord.File(path, filename=f"boxscore_{safe}.png")
#           )
#       except ValueError as e:
#           await interaction.followup.send(f"❌ {e}")
#

if __name__ == "__main__":
    name = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "LeBron James"
    generate_boxscore(name)
