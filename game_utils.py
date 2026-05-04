"""
A few small helpers that the stats server and the CLI stats collector both
need to use.
"""

import math


def sanitize(obj):
    # JSON can't encode inf or NaN, so swap them out for None.
    if isinstance(obj, float) and (math.isinf(obj) or math.isnan(obj)):
        return None
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize(v) for v in obj]
    return obj


def next_game_id(existing_games):
    max_id = 0
    for g in existing_games:
        try:
            gid = int(g.get("game_id", 0))
            if gid > max_id:
                max_id = gid
        except (ValueError, TypeError):
            pass
    return max_id + 1


def canonical_matchup(a, b):
    # Sort the agent names so "X vs Y" and "Y vs X" land in the same bucket.
    return " vs ".join(sorted([a, b]))


def batch_description(entry):
    parts = [f"{entry['total_games']} games"]
    parts.append(" / ".join(entry["matchups"]))
    if entry.get("time_limit_p1") or entry.get("time_limit_p2"):
        tl1 = entry.get("time_limit_p1", 0)
        tl2 = entry.get("time_limit_p2", 0)
        if tl1 == tl2 and tl1:
            parts.append(f"{tl1}s/move")
        else:
            if tl1:
                parts.append(f"P1 {tl1}s/move")
            if tl2:
                parts.append(f"P2 {tl2}s/move")
    elif entry.get("time_limit"):
        parts.append(f"{entry['time_limit']}s budget")
    if entry.get("seed") is not None:
        parts.append(f"seed {entry['seed']}")
    return " | ".join(parts)
