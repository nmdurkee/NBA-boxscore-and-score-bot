"""
generate_cards.py
-----------------
Finds every NBA team playing tonight, picks 10 players who average 20+ min/game,
generates a random prop line for each, and writes the results to Cards/Card1.txt
through Cards/Card10.txt.

Stat weight tiers:
  Tier 1 (50%)  — Points
  Tier 2 (24%)  — Rebounds, Assists  (12% each)
  Tier 3 (26%)  — 3PM, FTM, Steals, 2PM, OREB, DREB, FG%  (decreasing odds)

Line = random value in [avg × 0.70, avg × 1.30], rounded to nearest X.5
       so counting stats can never push.

Requirements:
    pip install nba_api pandas

Usage:
    python generate_cards.py
    -> Cards/Card1.txt ... Cards/Card10.txt

Run gather_player_stats.py first to cache stats and speed this up.
"""

import os
import json
import math
import random
import time
from datetime import date
from nba_api.stats.endpoints import (
    scoreboardv2,
    leaguedashplayerstats,
    commonteamroster,
)
from nba_api.stats.static import teams as nba_teams_static

SEASON      = "2025-26"
CARDS_DIR   = "Cards"
STATS_DIR   = "PlayerStats"
MIN_MINUTES = 20.0
NUM_CARDS   = 10

# (stat column, display label, weight)
STAT_POOL = [
    ("PTS",    "Points",              50),
    ("REB",    "Rebounds",            12),
    ("AST",    "Assists",             12),
    ("FG3M",   "3-Pointers Made",      7),
    ("FTM",    "Free Throws Made",     5),
    ("STL",    "Steals",               5),
    ("FG2M",   "2-Pointers Made",      4),
    ("OREB",   "Offensive Rebounds",   2),
    ("DREB",   "Defensive Rebounds",   2),
    ("FG_PCT", "Field Goal %",         1),
]

_COLS    = [s[0] for s in STAT_POOL]
_LABELS  = [s[1] for s in STAT_POOL]
_WEIGHTS = [s[2] for s in STAT_POOL]


# ─── Helpers ──────────────────────────────────────────────────────────────────

def round_to_half(value: float) -> float:
    """Round to nearest X.5 — counting stats are whole numbers so this prevents pushes."""
    return math.floor(value) + 0.5


def pick_stat(player_stats: dict):
    """Return (column, label, average_value) using weighted random choice."""
    for _ in range(10):  # retry if we land on a zero-average stat
        idx = random.choices(range(len(STAT_POOL)), weights=_WEIGHTS, k=1)[0]
        col, label = _COLS[idx], _LABELS[idx]
        avg = float(player_stats.get(col) or 0)
        if avg > 0:
            return col, label, avg
    # Fallback to points — they always score something
    return "PTS", "Points", float(player_stats.get("PTS") or 0)


def generate_line(avg: float, col: str) -> str:
    """Generate a prop line ±30% of the average, formatted for display."""
    if col == "FG_PCT":
        pct = avg * 100          # work in percentage space
        raw = random.uniform(pct * 0.70, pct * 1.30)
        line = round_to_half(raw)
        return f"{line:.1f}%"

    raw  = random.uniform(avg * 0.70, avg * 1.30)
    line = round_to_half(raw)
    line = max(line, 0.5)        # floor at 0.5
    return str(line)


# ─── Data fetching ─────────────────────────────────────────────────────────────

def load_player_stats() -> dict:
    """Load from JSON cache if available, otherwise fetch from API."""
    json_path = os.path.join(STATS_DIR, f"nba_stats_{SEASON}.json")
    if os.path.exists(json_path):
        print(f"Loading cached stats: {json_path}")
        with open(json_path, "r", encoding="utf-8") as f:
            records = json.load(f)
    else:
        print("No cache found — fetching player stats from NBA API...")
        time.sleep(1)
        df = leaguedashplayerstats.LeagueDashPlayerStats(
            season=SEASON,
            per_mode_detailed="PerGame",
            timeout=60,
        ).get_data_frames()[0]
        df["FG2M"] = df["FGM"] - df["FG3M"]
        records = df.to_dict(orient="records")

    return {int(p["PLAYER_ID"]): p for p in records}


def get_todays_team_ids() -> list[int]:
    """Return a flat list of team IDs playing tonight."""
    today = date.today().strftime("%Y-%m-%d")
    print(f"Checking for games on {today}...")
    time.sleep(0.8)

    board = scoreboardv2.ScoreboardV2(game_date=today, timeout=30)
    game_header = board.get_data_frames()[0]

    if game_header.empty:
        return []

    team_ids = set()
    for _, row in game_header.iterrows():
        team_ids.add(int(row["HOME_TEAM_ID"]))
        team_ids.add(int(row["VISITOR_TEAM_ID"]))

    num_games = len(game_header)
    print(f"  {num_games} game(s) tonight — {len(team_ids)} teams.")
    return list(team_ids)


def get_rosters(team_ids: list[int]) -> dict:
    """Return {player_id: {name, team_name, position}} for all teams playing tonight."""
    team_lookup = {t["id"]: t["full_name"] for t in nba_teams_static.get_teams()}
    rosters = {}

    for team_id in team_ids:
        time.sleep(0.7)  # stay under rate limit
        try:
            df = commonteamroster.CommonTeamRoster(
                team_id=team_id, season=SEASON, timeout=30
            ).get_data_frames()[0]
        except Exception as e:
            print(f"  Warning: roster fetch failed for team {team_id} — {e}")
            continue

        team_name = team_lookup.get(team_id, "Unknown")
        for _, player in df.iterrows():
            pid = int(player["PLAYER_ID"])
            rosters[pid] = {
                "name":      player["PLAYER"],
                "team_name": team_name,
                "position":  player.get("POSITION") or "N/A",
            }

    return rosters


# ─── Card generation ───────────────────────────────────────────────────────────

def build_eligible(rosters: dict, stats_by_id: dict) -> list[dict]:
    """Filter to players in tonight's rosters who average 20+ min/game."""
    eligible = []
    for pid, info in rosters.items():
        pstats = stats_by_id.get(pid)
        if not pstats:
            continue
        if float(pstats.get("MIN") or 0) >= MIN_MINUTES:
            eligible.append({**info, "stats": pstats})
    return eligible


def write_card(i: int, player: dict, col: str, label: str, avg: float, line: str):
    path = os.path.join(CARDS_DIR, f"Card{i}.txt")

    if col == "FG_PCT":
        avg_display = f"{avg * 100:.1f}%"
    else:
        avg_display = f"{avg:.1f}"

    with open(path, "w", encoding="utf-8") as f:
        f.write(f"=== PROP CARD {i} ===\n\n")
        f.write(f"Player:    {player['name']}\n")
        f.write(f"Team:      {player['team_name']}\n")
        f.write(f"Position:  {player['position']}\n\n")
        f.write(f"Stat:      {label}\n")
        f.write(f"Line:      {line}\n")
        f.write(f"(Season avg: {avg_display})\n")

    print(f"  Card {i:>2}: {player['name']:<26} {label:<22} {line}  (avg {avg_display})")


def main():
    os.makedirs(CARDS_DIR, exist_ok=True)

    stats_by_id = load_player_stats()
    team_ids    = get_todays_team_ids()

    if not team_ids:
        print("No games tonight — no cards generated.")
        return

    print("Fetching team rosters...")
    rosters  = get_rosters(team_ids)
    eligible = build_eligible(rosters, stats_by_id)

    print(f"\nEligible players (20+ min/game): {len(eligible)}")

    if not eligible:
        print("No eligible players found — no cards generated.")
        return

    num_cards = min(NUM_CARDS, len(eligible))
    if num_cards < NUM_CARDS:
        print(f"Only {num_cards} eligible players — generating {num_cards} cards.")

    # Remove old cards
    for fname in os.listdir(CARDS_DIR):
        if fname.startswith("Card") and fname.endswith(".txt"):
            os.remove(os.path.join(CARDS_DIR, fname))

    chosen = random.sample(eligible, num_cards)

    print(f"\nGenerating {num_cards} cards...\n")
    for i, player in enumerate(chosen, 1):
        col, label, avg = pick_stat(player["stats"])
        line = generate_line(avg, col)
        write_card(i, player, col, label, avg, line)

    print(f"\nCards saved to '{CARDS_DIR}/'")


if __name__ == "__main__":
    main()
