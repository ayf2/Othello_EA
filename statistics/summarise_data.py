"""
Build small aggregated summary files from the big raw experiment JSONs.

Reads statistics/data/rq1.json and statistics/data/rq3.json (which can be
several hundred MB) and writes statistics/data/rq1_summary.json and
statistics/data/rq3_summary.json. The summaries keep only the fields the
report tables/figures actually need.

    python statistics/summarise_data.py
"""

import json
import math
import os
from collections import defaultdict
from statistics import mean, stdev

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


def wilson_ci(wins, n, z=1.96):
    # Same Wilson CI as in stat_tests.py - kept here to avoid pulling in
    # scipy just for the summary script.
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def evolutionary_player(g):
    # Return the evolutionary agent's name for this game, or None.
    for agent in (g.get("player_1_agent"), g.get("player_2_agent")):
        if agent in ("genetic_agent", "rhea_agent"):
            return agent
    return None


def summarise_games(games):
    # Bucket games by (sorted matchup, time limit p1, time limit p2,
    # minimax depth) and produce one summary entry per bucket.
    buckets = defaultdict(list)
    for g in games:
        p1, p2 = g.get("player_1_agent"), g.get("player_2_agent")
        if not p1 or not p2:
            continue
        matchup = " vs ".join(sorted([p1, p2]))
        key = (
            matchup,
            g.get("time_limit_p1"),
            g.get("time_limit_p2"),
            g.get("minimax_depth"),
        )
        buckets[key].append(g)

    def _sort_key(item):
        (matchup, tl1, tl2, depth), _ = item
        return (
            matchup,
            -1.0 if tl1 is None else float(tl1),
            -1.0 if tl2 is None else float(tl2),
            -1 if depth is None else int(depth),
        )

    summaries = []
    for (matchup, tl1, tl2, depth), bucket in sorted(buckets.items(), key=_sort_key):
        wins_by_agent = defaultdict(int)
        draws = 0
        score_diffs = []
        moves = []
        avg_times = {"player_1": [], "player_2": []}

        for g in bucket:
            winner = g.get("winner")
            if winner in (None, "draw", "tie"):
                draws += 1
            else:
                wins_by_agent[winner] += 1
            score_diffs.append(
                (g.get("player_1_score", 0) or 0) - (g.get("player_2_score", 0) or 0)
            )
            moves.append(g.get("total_moves", 0) or 0)
            for who in ("player_1", "player_2"):
                t = g.get(f"{who}_avg_time")
                if t is not None:
                    avg_times[who].append(t)

        n = len(bucket)
        per_agent = []
        for agent, wins in sorted(wins_by_agent.items()):
            lo, hi = wilson_ci(wins, n)
            per_agent.append(
                {
                    "agent": agent,
                    "wins": wins,
                    "win_rate": round(wins / n, 4) if n else 0.0,
                    "wilson_95_ci": [round(lo, 4), round(hi, 4)],
                }
            )

        summaries.append(
            {
                "matchup": matchup,
                "time_limit_player_1_seconds": tl1,
                "time_limit_player_2_seconds": tl2,
                "minimax_depth": depth,
                "n_games": n,
                "draws": draws,
                "winners": per_agent,
                "score_difference": {
                    "mean": round(mean(score_diffs), 3) if score_diffs else 0.0,
                    "stdev": round(stdev(score_diffs), 3) if len(score_diffs) > 1 else 0.0,
                    "min": min(score_diffs) if score_diffs else 0,
                    "max": max(score_diffs) if score_diffs else 0,
                },
                "moves_per_game": {
                    "mean": round(mean(moves), 2) if moves else 0.0,
                    "stdev": round(stdev(moves), 2) if len(moves) > 1 else 0.0,
                },
                "average_time_per_move_seconds": {
                    "player_1_mean": round(mean(avg_times["player_1"]), 4)
                    if avg_times["player_1"]
                    else None,
                    "player_2_mean": round(mean(avg_times["player_2"]), 4)
                    if avg_times["player_2"]
                    else None,
                },
            }
        )
    return {
        "schema_version": 1,
        "n_conditions": len(summaries),
        "n_games_total": sum(s["n_games"] for s in summaries),
        "conditions": summaries,
    }


def main():
    for stem in ("rq1", "rq3"):
        src = os.path.join(DATA_DIR, f"{stem}.json")
        dst = os.path.join(DATA_DIR, f"{stem}_summary.json")
        if not os.path.exists(src):
            print(f"[skip] {src} not found")
            continue
        print(f"[load] {src} ...")
        with open(src) as f:
            payload = json.load(f)
        games = payload.get("games", [])
        print(f"       {len(games)} games loaded")
        summary = summarise_games(games)
        with open(dst, "w") as f:
            json.dump(summary, f, indent=2)
        size_kb = os.path.getsize(dst) / 1024
        print(
            f"[save] {dst}  ({summary['n_conditions']} conditions, "
            f"{summary['n_games_total']} games, {size_kb:.1f} KB)"
        )


if __name__ == "__main__":
    main()
