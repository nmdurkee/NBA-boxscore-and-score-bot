"""
generate_cards.py
-----------------
Generates two types of cards each day:

  Cards 1-10   Player prop cards — a random stat line for a player playing tonight.
  Cards 11+    Game winner cards — one per game, pick the outright winner (moneyline).

Prop stat weight tiers:
  Tier 1 (50%)  — Points
  Tier 2 (24%)  — Rebounds, Assists  (12% each)
  Tier 3 (26%)  — 3PM, FTM, Steals, 2PM, OREB, DREB, FG%  (decreasing odds)

Prop line = random value in [avg × 0.70, avg × 1.30], rounded to nearest X.5
            so counting stats can never push.

Odds algorithm:
  base_shift  = (line - avg) / avg          (how far line is from average)
  opp_shift   = opponent defensive rank adjustment (scoring stats only)
  total_shift = base_shift + opp_shift
  Positive total_shift → over is harder → over pays more, under pays less.
  A vig of 4.5% is baked in so the house has an edge.

Card format: KEY: VALUE  (one per line) for easy parsing when drawing cards.

Requirements:
    pip install nba_api pandas requests

Usage:
    python generate_cards.py
    -> Cards/Card1.txt  ...  Card10.txt  (props)
    -> Cards/Card11.txt ...              (game winners)

Run gather_player_stats.py first to cache stats and speed this up.
"""

import os
import json
import math
import random
import time
import requests
from datetime import date
from nba_api.stats.endpoints import (
    scoreboardv3,
    leaguedashplayerstats,
    leaguedashteamstats,
    commonteamroster,
)
from nba_api.stats.static import teams as nba_teams_static

SEASON      = "2025-26"
CARDS_DIR   = "Cards"
STATS_DIR   = "PlayerStats"
MIN_MINUTES = 20.0
NUM_CARDS   = 10
VIG         = 0.045   # 4.5% total vig split evenly between over and under

ESPN_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
ESPN_INJURY_URL     = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"

# Players with these statuses are excluded from card generation
SKIP_STATUSES = {"out", "injured reserve", "suspension"}

# Stat pool: (column, display label, weight)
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

# Maps each scoring stat to the opponent defensive rank column that matters most
STAT_TO_OPP_RANK_COL = {
    "PTS":    "OPP_PTS_RANK",
    "FG2M":   "OPP_FG2M_RANK",   # calculated column
    "FG3M":   "OPP_FG3M_RANK",
    "FTM":    "OPP_FTM_RANK",
    "FG_PCT": "OPP_FG_PCT_RANK",
}


# ─── Helpers ──────────────────────────────────────────────────────────────────

def round_to_half(value: float) -> float:
    """Always returns X.5 — counting stats are whole numbers so this prevents pushes."""
    return math.floor(value) + 0.5


def prob_to_american(prob: float) -> int:
    """Convert implied probability to American odds integer."""
    prob = max(0.01, min(0.99, prob))
    if prob >= 0.5:
        return int(round(-(prob / (1 - prob)) * 100))
    else:
        return int(round(((1 - prob) / prob) * 100))


def fmt_american(ml: int) -> str:
    return f"+{ml}" if ml > 0 else str(ml)


def fmt_ml(odds) -> str:
    """Format a moneyline value from ESPN (may arrive as string)."""
    if odds is None:
        return "N/A"
    try:
        odds = float(odds)
    except (ValueError, TypeError):
        return "N/A"
    return fmt_american(int(odds))


# ─── Odds algorithm ───────────────────────────────────────────────────────────

def opp_shift_from_rank(rank: int) -> float:
    """
    Convert defensive rank (1=best, 30=worst) to a shift on the over difficulty.
    Positive shift = harder to go over (good defense).
    """
    if rank <= 5:   return +0.05
    if rank <= 10:  return +0.025
    if rank <= 20:  return  0.0
    if rank <= 25:  return -0.025
    return -0.05


def calculate_odds(avg: float, line: float, col: str, opp_rank: int = 15) -> tuple[str, str]:
    """
    Return (over_ml_str, under_ml_str).

    base_shift  = (line - avg) / avg
    opp_adj     = opponent defensive rank adjustment (scoring stats only)
    total_shift > 0  →  over is harder  →  over pays more
    total_shift < 0  →  under is harder →  under pays more
    """
    # Work in the same numeric space for FG_PCT (convert avg from decimal to %)
    if col == "FG_PCT":
        avg = avg * 100

    base_shift  = (line - avg) / avg if avg != 0 else 0.0
    adj         = opp_shift_from_rank(opp_rank) if col in STAT_TO_OPP_RANK_COL else 0.0
    total_shift = max(-0.35, min(0.35, base_shift + adj))

    # True win probability for each side
    over_true  = max(0.20, min(0.80, 0.50 - total_shift * 0.50))
    under_true = 1.0 - over_true

    # Apply vig (split evenly)
    over_ml  = prob_to_american(over_true  + VIG / 2)
    under_ml = prob_to_american(under_true + VIG / 2)

    return fmt_american(over_ml), fmt_american(under_ml)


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


def get_team_def_data() -> dict:
    """
    Fetch opponent stats per team and return:
      { team_full_name: { "OPP_PTS_RANK": int, "OPP_FG3M_RANK": int, ... } }
    Rank 1 = best defense (fewest allowed), 30 = worst.
    """
    print("Fetching team defensive data...")
    time.sleep(0.8)
    df = leaguedashteamstats.LeagueDashTeamStats(
        season=SEASON,
        per_mode_detailed="PerGame",
        measure_type_detailed_defense="Opponent",
        timeout=60,
    ).get_data_frames()[0]

    # Calculate 2-point field goals allowed and rank it
    df["OPP_FG2M"] = df["OPP_FGM"] - df["OPP_FG3M"]
    df["OPP_FG2M_RANK"] = df["OPP_FG2M"].rank(method="min").astype(int)

    rank_cols = ["OPP_PTS_RANK", "OPP_FG3M_RANK", "OPP_FTM_RANK",
                 "OPP_FG_PCT_RANK", "OPP_FG2M_RANK"]

    result = {}
    for _, row in df.iterrows():
        result[row["TEAM_NAME"]] = {col: int(row[col]) for col in rank_cols}

    return result


def get_todays_team_ids() -> tuple[list[int], dict, list[dict]]:
    """
    Return (team_ids, opp_name_map, nba_games).

    opp_name_map: {team_full_name: opponent_full_name}
    nba_games:    [{away_name, away_abbr, home_name, home_abbr, away_ml, home_ml}]
    All sourced from ScoreboardV3 so the game list is always correct.
    First team in each group = away; second = home (NBA API convention).
    """
    today = date.today().strftime("%Y-%m-%d")
    print(f"Checking for games on {today}...")
    time.sleep(0.8)

    board = scoreboardv3.ScoreboardV3(game_date=today, timeout=30)
    dfs     = board.get_data_frames()
    game_df = dfs[1]
    team_df = dfs[2]

    if team_df.empty:
        return [], {}, []

    team_ids     = list(team_df["teamId"].astype(int).unique())
    opp_name_map = {}
    nba_games    = []

    if "gameId" in team_df.columns:
        for _, grp in team_df.groupby("gameId"):
            grp = grp.reset_index(drop=True)
            if len(grp) < 2:
                continue
            # ScoreboardV3 lists HOME team first, AWAY team second
            home_row = grp.iloc[0]
            away_row = grp.iloc[1]
            home_name = f"{home_row['teamCity']} {home_row['teamName']}"
            away_name = f"{away_row['teamCity']} {away_row['teamName']}"
            opp_name_map[away_name] = home_name
            opp_name_map[home_name] = away_name
            nba_games.append({
                "away_name": away_name, "away_abbr": away_row["teamTricode"],
                "home_name": home_name, "home_abbr": home_row["teamTricode"],
                "away_ml": None, "home_ml": None,
            })

    print(f"  {len(game_df)} game(s) tonight — {len(team_ids)} teams.")
    return team_ids, opp_name_map, nba_games


def get_espn_odds() -> dict:
    """
    Fetch moneyline odds from ESPN (with today's date parameter) and return
    {team_abbr_upper: (away_ml, home_ml)} keyed by the AWAY team abbreviation.
    Used only to overlay odds onto the ScoreboardV3 game list.
    """
    today_str = date.today().strftime("%Y%m%d")
    try:
        resp = requests.get(f"{ESPN_SCOREBOARD_URL}?dates={today_str}", timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"  Warning: could not fetch ESPN odds — {e}")
        return {}

    odds_map = {}   # away_abbr_upper -> (away_ml_str, home_ml_str)
    for event in data.get("events", []):
        comp      = event.get("competitions", [{}])[0]
        away_abbr = None
        for team in comp.get("competitors", []):
            if team.get("homeAway") == "away":
                away_abbr = team.get("team", {}).get("abbreviation", "").upper()

        odds_list = comp.get("odds", [])
        if odds_list and away_abbr:
            ml      = odds_list[0].get("moneyline", {})
            away_ml = ml.get("away", {}).get("close", {}).get("odds")
            home_ml = ml.get("home", {}).get("close", {}).get("odds")
            if away_ml and home_ml:
                odds_map[away_abbr] = (away_ml, home_ml)

    return odds_map


def get_rosters(team_ids: list[int]) -> dict:
    """Return {player_id: {name, team_name, position}} for all teams playing tonight."""
    team_lookup = {t["id"]: t["full_name"] for t in nba_teams_static.get_teams()}
    rosters = {}

    for team_id in team_ids:
        time.sleep(0.7)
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


def get_out_players() -> set[str]:
    """Return a lowercase set of player names currently listed as Out."""
    try:
        resp = requests.get(ESPN_INJURY_URL, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"  Warning: could not fetch injury report — {e}")
        return set()

    out_names = set()
    for team_entry in data.get("injuries", []):
        for injury in team_entry.get("injuries", []):
            status = injury.get("status", "").lower()
            if status in SKIP_STATUSES:
                name = injury.get("athlete", {}).get("displayName", "")
                if name:
                    out_names.add(name.lower())

    return out_names


# ─── Prop card logic ──────────────────────────────────────────────────────────

def build_eligible(rosters: dict, stats_by_id: dict, out_players: set[str]) -> list[dict]:
    """Filter to players in tonight's rosters who average 20+ min/game and aren't Out."""
    eligible = []
    for pid, info in rosters.items():
        if info["name"].lower() in out_players:
            continue
        pstats = stats_by_id.get(pid)
        if not pstats:
            continue
        if float(pstats.get("MIN") or 0) >= MIN_MINUTES:
            eligible.append({**info, "stats": pstats})
    return eligible


def pick_stat(player_stats: dict):
    """Return (column, label, average_value) using weighted random choice."""
    for _ in range(10):
        idx   = random.choices(range(len(STAT_POOL)), weights=_WEIGHTS, k=1)[0]
        col   = _COLS[idx]
        label = _LABELS[idx]
        avg   = float(player_stats.get(col) or 0)
        if avg > 0:
            return col, label, avg
    return "PTS", "Points", float(player_stats.get("PTS") or 0)


def generate_line(avg: float, col: str) -> tuple[float, str]:
    """
    Return (line_value, line_display).
    line_value is always numeric (FG_PCT expressed as percentage).
    """
    if col == "FG_PCT":
        pct  = avg * 100
        raw  = random.uniform(pct * 0.70, pct * 1.30)
        line = round_to_half(raw)
        return line, f"{line:.1f}%"

    raw  = random.uniform(avg * 0.70, avg * 1.30)
    line = max(round_to_half(raw), 0.5)
    return line, str(line)


# ─── Card writers ─────────────────────────────────────────────────────────────

def write_prop_card(i: int, player: dict, col: str, label: str,
                    avg: float, line_val: float, line_display: str,
                    over_ml: str, under_ml: str):
    path = os.path.join(CARDS_DIR, f"Card{i}.txt")

    avg_display = f"{avg * 100:.1f}%" if col == "FG_PCT" else f"{avg:.1f}"

    with open(path, "w", encoding="utf-8") as f:
        f.write(f"TYPE: PROP\n")
        f.write(f"DATE: {date.today().strftime('%b %d, %Y').upper()}\n")
        f.write(f"PLAYER: {player['name']}\n")
        f.write(f"TEAM: {player['team_name']}\n")
        f.write(f"TEAM_ABBR: {player['stats'].get('TEAM_ABBREVIATION', '')}\n")
        f.write(f"PLAYER_ID: {int(player['stats'].get('PLAYER_ID', 0))}\n")
        f.write(f"OPPONENT_ABBR: {player.get('opponent_abbr', '')}\n")
        f.write(f"POSITION: {player['position']}\n")
        f.write(f"STAT: {label}\n")
        f.write(f"LINE: {line_display}\n")
        f.write(f"OVER: {over_ml}\n")
        f.write(f"UNDER: {under_ml}\n")
        f.write(f"AVG: {avg_display}\n")

    print(f"  Card {i:>2}: {player['name']:<26} {label:<22} "
          f"{line_display:<7}  Over {over_ml}  Under {under_ml}  (avg {avg_display})")


def write_game_card(i: int, game: dict):
    path = os.path.join(CARDS_DIR, f"Card{i}.txt")

    away    = game["away_name"]
    home    = game["home_name"]
    away_ml = fmt_ml(game["away_ml"])
    home_ml = fmt_ml(game["home_ml"])

    away_abbr = game.get("away_abbr") or ""
    home_abbr = game.get("home_abbr") or ""

    with open(path, "w", encoding="utf-8") as f:
        f.write(f"TYPE: GAME\n")
        f.write(f"DATE: {date.today().strftime('%b %d, %Y').upper()}\n")
        f.write(f"AWAY: {away}\n")
        f.write(f"AWAY_ABBR: {away_abbr}\n")
        f.write(f"HOME: {home}\n")
        f.write(f"HOME_ABBR: {home_abbr}\n")
        f.write(f"AWAY_ML: {away_ml}\n")
        f.write(f"HOME_ML: {home_ml}\n")

    print(f"  Card {i:>2}: {away} @ {home}  ({away_ml} / {home_ml})")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    os.makedirs(CARDS_DIR, exist_ok=True)

    stats_by_id                      = load_player_stats()
    def_data                         = get_team_def_data()
    team_ids, opp_name_map, nba_games = get_todays_team_ids()

    if not team_ids:
        print("No games tonight — no cards generated.")
        return

    print("Fetching injury report...")
    out_players = get_out_players()
    print(f"  {len(out_players)} player(s) marked Out — will be skipped.")

    print("Fetching ESPN moneyline odds...")
    espn_odds = get_espn_odds()

    # Overlay ESPN odds onto the ScoreboardV3 game list
    for g in nba_games:
        away_key = g["away_abbr"].upper()
        if away_key in espn_odds:
            raw_away, raw_home = espn_odds[away_key]
            g["away_ml"] = raw_away
            g["home_ml"] = raw_home

    # Opponent map from ScoreboardV3 is the authoritative source
    opponent_map = dict(opp_name_map)

    print("Fetching team rosters...")
    rosters  = get_rosters(team_ids)
    eligible = build_eligible(rosters, stats_by_id, out_players)

    print(f"\nEligible players (20+ min/game, not Out): {len(eligible)}")

    if not eligible:
        print("No eligible players found — no cards generated.")
        return

    num_cards = min(NUM_CARDS, len(eligible))
    if num_cards < NUM_CARDS:
        print(f"Only {num_cards} eligible players — generating {num_cards} prop cards.")

    # Clear old cards
    for fname in os.listdir(CARDS_DIR):
        if fname.startswith("Card") and fname.endswith(".txt"):
            os.remove(os.path.join(CARDS_DIR, fname))

    chosen = random.sample(eligible, num_cards)

    # Build team name → abbreviation lookup for opponent field
    team_abbr_lookup = {t["full_name"]: t["abbreviation"] for t in nba_teams_static.get_teams()}

    print(f"\nGenerating {num_cards} prop cards...\n")
    for i, player in enumerate(chosen, 1):
        col, label, avg = pick_stat(player["stats"])
        line_val, line_display = generate_line(avg, col)

        # Opponent info
        opp_team  = opponent_map.get(player["team_name"])
        opp_ranks = def_data.get(opp_team, {}) if opp_team else {}
        rank_col  = STAT_TO_OPP_RANK_COL.get(col)
        opp_rank  = opp_ranks.get(rank_col, 15) if rank_col else 15
        player["opponent_abbr"] = team_abbr_lookup.get(opp_team, "") if opp_team else ""

        over_ml, under_ml = calculate_odds(avg, line_val, col, opp_rank)
        write_prop_card(i, player, col, label, avg, line_val, line_display, over_ml, under_ml)

    if nba_games:
        print(f"\nGenerating {len(nba_games)} game winner card(s)...\n")
        for j, game in enumerate(nba_games, start=num_cards + 1):
            write_game_card(j, game)
    else:
        print("\nNo game data available — skipping game cards.")

    total = num_cards + len(nba_games)
    print(f"\n{total} card(s) saved to '{CARDS_DIR}/'  ({num_cards} props + {len(nba_games)} games)")


if __name__ == "__main__":
    main()
