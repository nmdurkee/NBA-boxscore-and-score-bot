"""
gather_player_stats.py
----------------------
Fetches every active NBA player's per-game averages for the current season
and saves them to PlayerStats/ as both a human-readable text file and a
JSON file (used by generate_cards.py to avoid redundant API calls).

Requirements:
    pip install nba_api pandas

Usage:
    python gather_player_stats.py
    -> PlayerStats/nba_stats_2025-26.txt
    -> PlayerStats/nba_stats_2025-26.json
"""

import os
import json
import time
from datetime import datetime
from nba_api.stats.endpoints import leaguedashplayerstats

SEASON     = "2025-26"
OUTPUT_DIR = "PlayerStats"


def fetch_stats():
    print(f"Fetching player stats for {SEASON} season (this may take a moment)...")
    time.sleep(1)
    endpoint = leaguedashplayerstats.LeagueDashPlayerStats(
        season=SEASON,
        per_mode_detailed="PerGame",
        timeout=60,
    )
    df = endpoint.get_data_frames()[0]
    df["FG2M"] = df["FGM"] - df["FG3M"]
    return df


def save_text(df, path):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"NBA Player Stats — {SEASON} Season (Per Game Averages)\n")
        f.write(f"Generated : {timestamp}\n")
        f.write(f"Players   : {len(df)}\n")
        f.write("=" * 110 + "\n\n")

        for _, r in df.iterrows():
            f.write(f"{'─' * 80}\n")
            f.write(
                f"  {r['PLAYER_NAME']:<28} | {r['TEAM_ABBREVIATION']:<4} | "
                f"GP: {int(r['GP']):<3} | MIN: {r['MIN']:.1f}\n"
            )
            f.write(
                f"  PTS:{r['PTS']:>6.1f}   REB:{r['REB']:>6.1f}   AST:{r['AST']:>6.1f}"
                f"   STL:{r['STL']:>6.1f}   BLK:{r['BLK']:>6.1f}   TOV:{r['TOV']:>6.1f}\n"
            )
            f.write(
                f"  FGM:{r['FGM']:>6.1f}   FGA:{r['FGA']:>6.1f}   FG%:{r['FG_PCT']*100:>6.1f}%"
                f"   2PM:{r['FG2M']:>6.1f}\n"
            )
            f.write(
                f"  3PM:{r['FG3M']:>6.1f}   3PA:{r['FG3A']:>6.1f}   3P%:{r['FG3_PCT']*100:>6.1f}%\n"
            )
            f.write(
                f"  FTM:{r['FTM']:>6.1f}   FTA:{r['FTA']:>6.1f}   FT%:{r['FT_PCT']*100:>6.1f}%"
                f"   OREB:{r['OREB']:>5.1f}   DREB:{r['DREB']:>5.1f}\n"
            )
            f.write("\n")

    print(f"  Text  -> {path}")


def save_json(df, path):
    records = df.to_dict(orient="records")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, default=str)
    print(f"  JSON  -> {path}")


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    df = fetch_stats()

    base = f"nba_stats_{SEASON}"
    save_text(df, os.path.join(OUTPUT_DIR, f"{base}.txt"))
    save_json(df, os.path.join(OUTPUT_DIR, f"{base}.json"))

    print(f"\nDone — {len(df)} players saved.")


if __name__ == "__main__":
    main()
