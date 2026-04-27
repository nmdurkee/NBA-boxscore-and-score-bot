"""
download_assets.py
------------------
One-time setup: downloads every NBA team logo and every player headshot
into Assets/logos/ and Assets/headshots/ so draw_cards.py runs fast
and works offline.

Skips files that are already on disk so re-running is safe.

Requirements:
    pip install nba_api requests

Usage:
    python download_assets.py
"""

import os
import json
import time
import requests
from nba_api.stats.static import teams as nba_teams_static

SEASON       = "2025-26"
STATS_DIR    = "PlayerStats"
ASSETS_DIR   = "Assets"
HEADSHOT_DIR = os.path.join(ASSETS_DIR, "headshots")
LOGO_DIR     = os.path.join(ASSETS_DIR, "logos")

HEADSHOT_URL = "https://cdn.nba.com/headshots/nba/latest/1040x760/{pid}.png"
LOGO_URL     = "https://a.espncdn.com/i/teamlogos/nba/500/{abbr}.png"

HEADERS = {"User-Agent": "Mozilla/5.0"}

# NBA abbreviation → ESPN abbreviation where they differ
ESPN_ABBR_MAP = {
    "GSW": "gs",
    "NOP": "no",
    "NYK": "ny",
    "SAS": "sa",
    "UTA": "utah",
    "WSH": "wsh",
}

def espn_abbr(nba_abbr: str) -> str:
    return ESPN_ABBR_MAP.get(nba_abbr.upper(), nba_abbr.lower())


def download(url: str, path: str, label: str = "") -> bool:
    """Download url → path. Returns True on success."""
    try:
        r = requests.get(url, timeout=15, headers=HEADERS)
        r.raise_for_status()
        with open(path, "wb") as f:
            f.write(r.content)
        return True
    except Exception as e:
        print(f"    FAIL  {label}: {e}")
        return False


def download_logos():
    os.makedirs(LOGO_DIR, exist_ok=True)
    teams = nba_teams_static.get_teams()
    print(f"Team logos ({len(teams)} teams)...")
    ok = skip = fail = 0
    for team in teams:
        nba_abbr  = team["abbreviation"]
        abbr      = espn_abbr(nba_abbr)            # ESPN may differ from NBA
        path      = os.path.join(LOGO_DIR, f"{nba_abbr.lower()}.png")  # saved by NBA abbr
        if os.path.exists(path):
            skip += 1
            continue
        if download(LOGO_URL.format(abbr=abbr), path, nba_abbr):
            ok += 1
        else:
            fail += 1
        time.sleep(0.3)
    print(f"  {ok} downloaded  {skip} already cached  {fail} failed\n")


def download_headshots():
    json_path = os.path.join(STATS_DIR, f"nba_stats_{SEASON}.json")
    if not os.path.exists(json_path):
        print("Player stats JSON not found — run gather_player_stats.py first.")
        return

    with open(json_path, encoding="utf-8") as f:
        players = json.load(f)

    os.makedirs(HEADSHOT_DIR, exist_ok=True)
    total = len(players)
    print(f"Player headshots ({total} players) — this takes a few minutes...")
    ok = skip = fail = 0

    for i, player in enumerate(players, 1):
        pid  = int(player["PLAYER_ID"])
        name = player.get("PLAYER_NAME", str(pid))
        path = os.path.join(HEADSHOT_DIR, f"{pid}.png")

        if os.path.exists(path):
            skip += 1
        elif download(HEADSHOT_URL.format(pid=pid), path, name):
            ok += 1
        else:
            fail += 1

        if i % 50 == 0:
            print(f"  {i}/{total}  ({ok} new, {skip} cached, {fail} failed)")

        time.sleep(0.4)

    print(f"\n  Done — {ok} downloaded  {skip} already cached  {fail} failed")


def main():
    print("=== NBA Asset Downloader ===\n")
    download_logos()
    download_headshots()
    print("\nAll assets saved to Assets/")


if __name__ == "__main__":
    main()
