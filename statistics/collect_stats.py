"""
CLI script that runs a batch of agent-vs-agent games and writes the per-game
results into statistics/data/<output>.json so the dashboard can pick them up.

Examples:
    python statistics/collect_stats.py                           # 10 games per matchup
    python statistics/collect_stats.py --runs 20
    python statistics/collect_stats.py --runs 5 --append
    python statistics/collect_stats.py --matchups genetic_agent:rhea_agent
"""

import sys
import os
import io
import json
import argparse
import random
import datetime
import time
from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from copy import deepcopy

PROJECT_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, PROJECT_ROOT)

import numpy as np
from world import World
from constants import BOARD_SIZE
from utils import all_logging_disabled
from helpers import (
    init_board, check_endgame, count_capture, execute_move,
    get_valid_moves, random_move,
)
from store import AGENT_REGISTRY
from game_utils import sanitize, next_game_id, canonical_matchup, batch_description
import agents  # triggers the @register_agent decorators

DEFAULT_MATCHUPS = [
    ("genetic_agent", "rhea_agent"),
    ("genetic_agent", "minimax_agent"),
    ("genetic_agent", "random_agent"),
    ("rhea_agent", "minimax_agent"),
    ("rhea_agent", "random_agent"),
]

STATS_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(STATS_DIR, "data")
# Legacy default file path; kept around so older dashboards keep loading.
DATA_FILE = os.path.join(STATS_DIR, "game_data.json")


def _generate_filename():
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"games_{ts}.json"


def _build_batch_entry(matchups, runs, time_limit, time_limit_p1,
                       time_limit_p2, seed, minimax_depth=None):
    matchup_labels = []
    for a1, a2 in matchups:
        matchup_labels.append(f"{a1} vs {a2}")

    entry = {
        "matchups": matchup_labels,
        "runs_per_matchup": runs,
        "total_games": runs * len(matchups),
        "timestamp": datetime.datetime.now().isoformat(),
    }
    if seed is not None:
        entry["seed"] = seed
    if time_limit_p1 > 0:
        entry["time_limit_p1"] = time_limit_p1
    if time_limit_p2 > 0:
        entry["time_limit_p2"] = time_limit_p2
    if time_limit > 0:
        entry["time_limit"] = time_limit
    if minimax_depth is not None:
        entry["minimax_depth"] = minimax_depth
    return entry




def run_single_game(agent_1, agent_2, board_size=BOARD_SIZE,
                     display_ui=False, time_limit=0,
                     time_limit_p1=0, time_limit_p2=0,
                     minimax_depth=None):
    """
    Play one game and return the raw stats. If a per-move time limit is set
    for either player, agent.step() is run inside a worker thread and the
    move is replaced with a random one if the budget is blown; otherwise we
    fall back to the older cumulative time_limit path through World.
    """
    buf = io.StringIO()
    timeout = False

    tl_p1 = time_limit_p1 or 0
    tl_p2 = time_limit_p2 or 0
    use_per_agent = tl_p1 > 0 or tl_p2 > 0

    if use_per_agent:
        agent1_inst = AGENT_REGISTRY[agent_1]()
        agent2_inst = AGENT_REGISTRY[agent_2]()

        if minimax_depth is not None:
            for ag in (agent1_inst, agent2_inst):
                if hasattr(ag, 'depth'):
                    ag.depth = minimax_depth

        board = init_board(board_size)

        current_player = 1
        p1_times, p2_times = [], []
        p1_convergence, p2_convergence = [], []
        p1_eval_counts, p2_eval_counts = [], []
        p1c = int(np.count_nonzero(board == 1))
        p2c = int(np.count_nonzero(board == 2))
        score_progression = [[p1c, p2c]]

        while True:
            opponent = 2 if current_player == 1 else 1
            ended, _, _ = check_endgame(board, current_player, opponent)
            if ended:
                break

            valid = get_valid_moves(board, current_player)
            if not valid:
                current_player = opponent
                continue

            agent = agent1_inst if current_player == 1 else agent2_inst
            cur_tl = tl_p1 if current_player == 1 else tl_p2

            if cur_tl > 0:
                if hasattr(agent, 'time_limit'):
                    agent.time_limit = cur_tl
                safety_timeout = cur_tl + 1.0
                executor = ThreadPoolExecutor(max_workers=1)
                start_t = time.time()
                future = executor.submit(
                    agent.step, deepcopy(board), current_player, opponent)
                try:
                    move_pos = future.result(timeout=safety_timeout)
                    elapsed = time.time() - start_t
                except FuturesTimeoutError:
                    elapsed = time.time() - start_t
                    move_pos = None
                except Exception:
                    elapsed = time.time() - start_t
                    move_pos = None
                finally:
                    executor.shutdown(wait=False)
            else:
                try:
                    start_t = time.time()
                    move_pos = agent.step(
                        deepcopy(board), current_player, opponent)
                    elapsed = time.time() - start_t
                except Exception:
                    elapsed = time.time() - start_t
                    move_pos = None

            if (move_pos is None
                    or count_capture(board, move_pos, current_player) == 0):
                move_pos = random_move(board, current_player)

            conv = getattr(agent, 'last_turn_convergence', []) or []
            evals = getattr(agent, 'last_turn_eval_count', 0) or 0

            if current_player == 1:
                p1_times.append(round(elapsed, 6))
                p1_convergence.append(conv)
                p1_eval_counts.append(evals)
            else:
                p2_times.append(round(elapsed, 6))
                p2_convergence.append(conv)
                p2_eval_counts.append(evals)

            if move_pos:
                execute_move(board, move_pos, current_player)

            p1c = int(np.count_nonzero(board == 1))
            p2c = int(np.count_nonzero(board == 2))
            score_progression.append([p1c, p2c])
            current_player = opponent

        p0_score = int(np.count_nonzero(board == 1))
        p1_score = int(np.count_nonzero(board == 2))

        return {
            "player_1_score": p0_score,
            "player_2_score": p1_score,
            "player_1_times": p1_times,
            "player_2_times": p2_times,
            "player_1_convergence": p1_convergence,
            "player_2_convergence": p2_convergence,
            "player_1_eval_counts": p1_eval_counts,
            "player_2_eval_counts": p2_eval_counts,
            "score_progression": score_progression,
            "timeout": False,
        }

    # Older code path: cumulative time limit using World.
    with redirect_stdout(buf):
        world = World(
            player_1=agent_1,
            player_2=agent_2,
            board_size=board_size,
            display_ui=display_ui,
            autoplay=True,
        )

        score_progression = []
        p1c = int(np.count_nonzero(world.chess_board == 1))
        p2c = int(np.count_nonzero(world.chess_board == 2))
        score_progression.append([p1c, p2c])

        is_end, p0_score, p1_score = world.step()
        p1c = int(np.count_nonzero(world.chess_board == 1))
        p2c = int(np.count_nonzero(world.chess_board == 2))
        score_progression.append([p1c, p2c])

        while not is_end:
            if time_limit > 0:
                p0_cum = sum(world.p0_time)
                p1_cum = sum(world.p1_time)
                if p0_cum > time_limit or p1_cum > time_limit:
                    timeout = True
                    break

            is_end, p0_score, p1_score = world.step()
            p1c = int(np.count_nonzero(world.chess_board == 1))
            p2c = int(np.count_nonzero(world.chess_board == 2))
            score_progression.append([p1c, p2c])

    p0_score = int(np.count_nonzero(world.chess_board == 1))
    p1_score = int(np.count_nonzero(world.chess_board == 2))

    return {
        "player_1_score": int(p0_score),
        "player_2_score": int(p1_score),
        "player_1_times": [round(t, 6) for t in world.p0_time],
        "player_2_times": [round(t, 6) for t in world.p1_time],
        "score_progression": score_progression,
        "timeout": timeout,
    }


def collect_matchup_stats(agent_1, agent_2, num_runs, board_size=BOARD_SIZE,
                           display_ui=False, time_limit=0,
                           time_limit_p1=0, time_limit_p2=0,
                           base_seed=None, start_id=1,
                           minimax_depth=None):
    # Run num_runs games for the matchup, alternating who plays first, and
    # return one record per game.
    games = []

    for i in range(num_runs):
        game_seed = (base_seed + i) if base_seed is not None else None
        if game_seed is not None:
            np.random.seed(game_seed)
            random.seed(game_seed)

        swap = i % 2 == 1
        a1, a2 = (agent_2, agent_1) if swap else (agent_1, agent_2)

        # Time limits stay with each agent, not with the colour they happen
        # to play in this game.
        if swap:
            tl_a1, tl_a2 = time_limit_p2, time_limit_p1
        else:
            tl_a1, tl_a2 = time_limit_p1, time_limit_p2

        tl_parts = []
        if tl_a1 > 0:
            tl_parts.append(f"P1:{tl_a1}s")
        if tl_a2 > 0:
            tl_parts.append(f"P2:{tl_a2}s")
        tl_str = f" [{' '.join(tl_parts)}/move]" if tl_parts else ""
        if not tl_parts and time_limit > 0:
            tl_str = f" [limit: {time_limit}s]"

        seed_str = f" [seed:{game_seed}]" if game_seed is not None else ""
        print(f"  Game {i + 1}/{num_runs}: {a1} (P1) vs {a2} (P2){tl_str}{seed_str} ...",
              end=" ", flush=True)

        try:
            result = run_single_game(a1, a2, board_size,
                                     display_ui=display_ui,
                                     time_limit=time_limit,
                                     time_limit_p1=tl_a1,
                                     time_limit_p2=tl_a2,
                                     minimax_depth=minimax_depth)
        except Exception as e:
            print(f"ERROR: {e}")
            continue

        s1, s2 = result["player_1_score"], result["player_2_score"]
        p1t, p2t = result["player_1_times"], result["player_2_times"]
        timeout = result.get("timeout", False)

        if timeout:
            p0_cum = sum(p1t)
            p1_cum = sum(p2t)
            if p0_cum > time_limit:
                winner = a2
            else:
                winner = a1
        else:
            winner = a1 if s1 > s2 else (a2 if s2 > s1 else "draw")

        p1_evals = result.get("player_1_eval_counts", [])
        p2_evals = result.get("player_2_eval_counts", [])

        games.append({
            "game_id":           str(start_id + len(games)),
            "timestamp":         datetime.datetime.now().isoformat(),
            "matchup":           canonical_matchup(agent_1, agent_2),
            "player_1_agent":    a1,
            "player_2_agent":    a2,
            "player_1_score":    s1,
            "player_2_score":    s2,
            "winner":            winner,
            "board_size":        board_size,
            "total_moves":       len(p1t) + len(p2t),
            "player_1_times":    p1t,
            "player_2_times":    p2t,
            "player_1_avg_time": round(float(np.mean(p1t)) if p1t else 0, 6),
            "player_2_avg_time": round(float(np.mean(p2t)) if p2t else 0, 6),
            "player_1_max_time": round(float(np.max(p1t)) if p1t else 0, 6),
            "player_2_max_time": round(float(np.max(p2t)) if p2t else 0, 6),
            "player_1_eval_counts":  p1_evals,
            "player_2_eval_counts":  p2_evals,
            "player_1_total_evals":  sum(p1_evals) if p1_evals else 0,
            "player_2_total_evals":  sum(p2_evals) if p2_evals else 0,
            "player_1_convergence":  result.get("player_1_convergence", []),
            "player_2_convergence":  result.get("player_2_convergence", []),
            "score_progression": result.get("score_progression", []),
            "time_limit":        time_limit if time_limit > 0 else None,
            "time_limit_p1":     tl_a1 if tl_a1 > 0 else None,
            "time_limit_p2":     tl_a2 if tl_a2 > 0 else None,
            "timeout":           timeout,
            "seed":              game_seed,
            "minimax_depth":     minimax_depth,
        })

        w_str = f"{winner} wins on time!" if timeout else f"Winner: {winner}"
        evals_str = ""
        if sum(p1_evals) > 0 or sum(p2_evals) > 0:
            evals_str = f"  [evals: {sum(p1_evals)}/{sum(p2_evals)}]"
        print(f"Score: {s1}-{s2}  {w_str}{evals_str}")

    return games


def main():
    parser = argparse.ArgumentParser(
        description="Collect Othello game statistics for the web dashboard")
    parser.add_argument("--runs", type=int, default=10,
                        help="Number of games per matchup (default 10)")
    parser.add_argument("--matchups", nargs="*",
                        help="Matchups as agent1:agent2 (default: GA/RHEA/Random combos)")
    parser.add_argument("--board_size", type=int, default=BOARD_SIZE)
    parser.add_argument("--append", action="store_true",
                        help="Append to existing game_data.json instead of overwriting")
    parser.add_argument("-o", "--output", type=str, default=None,
                        help="JSON file inside data/ to save to (e.g. 'my_run.json'). "
                             "If the file exists, results are appended. "
                             "Omit to auto-generate a new file.")
    parser.add_argument("--display", action="store_true",
                        help="Show game UI (pygame window) during play")
    parser.add_argument("--time-limit", type=float, default=0,
                        help="Total time budget per agent in seconds (0 = no limit)")
    parser.add_argument("--time-limit-p1", type=float, default=0,
                        help="Per-move time limit for Player 1 in seconds (0 = no limit)")
    parser.add_argument("--time-limit-p2", type=float, default=0,
                        help="Per-move time limit for Player 2 in seconds (0 = no limit)")
    parser.add_argument("--seed", type=int, default=None,
                        help="Base random seed for reproducibility (default: none)")
    parser.add_argument("--minimax-depth", type=int, default=None,
                        help="Override minimax search depth (default: agent's own, usually 3)")
    args = parser.parse_args()

    matchups = ([tuple(m.split(":")) for m in args.matchups]
                if args.matchups else DEFAULT_MATCHUPS)

    os.makedirs(DATA_DIR, exist_ok=True)

    if args.output:
        fname = args.output if args.output.endswith(".json") else args.output + ".json"
        out_path = os.path.join(DATA_DIR, fname)
    elif args.append and os.path.exists(DATA_FILE):
        # Old --append behaviour: keep writing into game_data.json.
        out_path = DATA_FILE
    else:
        fname = _generate_filename()
        out_path = os.path.join(DATA_DIR, fname)

    if os.path.exists(out_path):
        with open(out_path, "r") as f:
            all_data = json.load(f)
    else:
        all_data = {"games": [], "summary": {"batches": []}, "last_updated": None}

    if "summary" not in all_data:
        all_data["summary"] = {"batches": []}

    next_id = next_game_id(all_data["games"])
    game_offset = 0
    for agent_1, agent_2 in matchups:
        tl_parts = []
        if args.time_limit_p1 > 0:
            tl_parts.append(f"P1:{args.time_limit_p1}s/move")
        if args.time_limit_p2 > 0:
            tl_parts.append(f"P2:{args.time_limit_p2}s/move")
        if not tl_parts and args.time_limit > 0:
            tl_parts.append(f"{args.time_limit}s/agent")
        tl_info = f", {' '.join(tl_parts)}" if tl_parts else ""
        seed_info = f", seed={args.seed}" if args.seed is not None else ""
        depth_info = f", minimax_depth={args.minimax_depth}" if args.minimax_depth is not None else ""
        print(f"\n{'=' * 60}")
        print(f"  Matchup: {agent_1} vs {agent_2}  ({args.runs} games{tl_info}{seed_info}{depth_info})")
        print(f"{'=' * 60}")

        matchup_seed = (args.seed + game_offset) if args.seed is not None else None

        with all_logging_disabled():
            new_games = collect_matchup_stats(
                agent_1, agent_2, args.runs, args.board_size,
                display_ui=args.display, time_limit=args.time_limit,
                time_limit_p1=args.time_limit_p1,
                time_limit_p2=args.time_limit_p2,
                base_seed=matchup_seed,
                start_id=next_id,
                minimax_depth=args.minimax_depth)

        all_data["games"].extend(new_games)
        next_id += len(new_games)
        game_offset += args.runs

    batch_entry = _build_batch_entry(
        matchups, args.runs, args.time_limit,
        args.time_limit_p1, args.time_limit_p2, args.seed,
        args.minimax_depth)
    all_data["summary"]["batches"].append(batch_entry)

    all_data["last_updated"] = datetime.datetime.now().isoformat()
    all_data = sanitize(all_data)
    with open(out_path, "w") as f:
        json.dump(all_data, f, indent=2)

    print(f"\n{'=' * 60}")
    print(f"  Results saved to {out_path}")
    print(f"      Total games in file: {len(all_data['games'])}")
    print(f"      Batches recorded: {len(all_data['summary']['batches'])}")
    for be in all_data["summary"]["batches"]:
        print(f"        - {batch_description(be)}")
    print(f"      Serve the dashboard:")
    print(f"        python statistics/server.py")
    print(f"      Then open  http://localhost:8080")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
