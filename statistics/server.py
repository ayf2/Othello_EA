"""
Flask server for the Othello stats / runner / play-vs-AI / study pages.

Run with `python statistics/server.py` and open http://localhost:8080.
"""

import subprocess
import json
import os
import sys
import uuid
import threading
import queue
import time
import random
import datetime
import traceback
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError

import numpy as np
from flask import Flask, Response, request, jsonify, send_from_directory

STATS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.join(STATS_DIR, "..")
DATA_DIR = os.path.join(STATS_DIR, "data")
# Old default data file kept around so existing dashboards keep working.
DATA_FILE = os.path.join(STATS_DIR, "game_data.json")

sys.path.insert(0, PROJECT_ROOT)
from store import AGENT_REGISTRY
from helpers import count_capture, execute_move, check_endgame, get_valid_moves, random_move, init_board
from constants import BOARD_SIZE
from game_utils import sanitize, next_game_id, canonical_matchup, batch_description
import agents  # triggers the @register_agent decorators
import re as _re


def _resolve_data_path(filename=None):
    os.makedirs(DATA_DIR, exist_ok=True)
    if filename:
        safe = os.path.basename(filename)
        if not safe.endswith(".json"):
            safe += ".json"
        return os.path.join(DATA_DIR, safe)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join(DATA_DIR, f"games_{ts}.json")


def _load_data(path):
    if os.path.exists(path):
        with open(path, "r") as f:
            data = json.load(f)
        if "summary" not in data:
            data["summary"] = {"batches": []}
        return data
    return {"games": [], "summary": {"batches": []}, "last_updated": None}


def _save_data(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data["last_updated"] = datetime.datetime.now().isoformat()
    data = sanitize(data)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


# human_agent needs keyboard input so it isn't useful here
AVAILABLE_AGENTS = [
    "genetic_agent",
    "rhea_agent",
    "random_agent",
    "minimax_agent",
]

app = Flask(__name__)

# Active and finished AI vs AI runs, keyed by run_id.
runs: dict = {}

# Active human-vs-AI play sessions, keyed by session id.
play_sessions: dict = {}


# Static file routes
@app.route("/")
def dashboard():
    return send_from_directory(STATS_DIR, "index.html")


@app.route("/runner")
def runner():
    return send_from_directory(STATS_DIR, "runner.html")


@app.route("/play")
def play():
    return send_from_directory(STATS_DIR, "play.html")


@app.route("/study")
def study():
    return send_from_directory(STATS_DIR, "study.html")


@app.route("/css/<path:filename>")
def serve_css(filename):
    return send_from_directory(os.path.join(STATS_DIR, "css"), filename)


@app.route("/js/<path:filename>")
def serve_js(filename):
    return send_from_directory(os.path.join(STATS_DIR, "js"), filename)


@app.route("/game_data.json")
def serve_game_data():
    return send_from_directory(STATS_DIR, "game_data.json")


@app.route("/data/<path:filename>")
def serve_data_file(filename):
    safe = os.path.basename(filename)
    return send_from_directory(DATA_DIR, safe)


# API routes

@app.route("/api/agents")
def get_agents():
    return jsonify(AVAILABLE_AGENTS)


@app.route("/api/data-files")
def list_data_files():
    os.makedirs(DATA_DIR, exist_ok=True)
    files = []
    for fname in sorted(os.listdir(DATA_DIR)):
        if not fname.endswith(".json"):
            continue
        fpath = os.path.join(DATA_DIR, fname)
        try:
            with open(fpath, "r") as f:
                d = json.load(f)
            game_count = len(d.get("games", []))
            summary = d.get("summary", {})
            batches = summary.get("batches", [])
            descriptions = [batch_description(b) for b in batches]
            files.append({
                "filename": fname,
                "game_count": game_count,
                "last_updated": d.get("last_updated"),
                "batch_count": len(batches),
                "descriptions": descriptions,
            })
        except (json.JSONDecodeError, IOError):
            files.append({
                "filename": fname,
                "game_count": 0,
                "last_updated": None,
                "batch_count": 0,
                "descriptions": [],
            })
    return jsonify(files)


@app.route("/api/clear-data", methods=["POST"])
def clear_data():
    body = request.get_json(force=True) if request.data else {}
    target = body.get("file")
    if target:
        path = _resolve_data_path(target)
        if os.path.exists(path):
            os.remove(path)
            return jsonify({"ok": True, "message": f"Deleted {os.path.basename(path)}"})
        return jsonify({"ok": False, "error": "File not found"}), 404
    data_file = os.path.join(STATS_DIR, "game_data.json")
    empty = {"games": [], "summary": {"batches": []}, "last_updated": None}
    with open(data_file, "w") as f:
        json.dump(empty, f, indent=2)
    return jsonify({"ok": True, "message": "All game data has been cleared."})


@app.route("/api/study/participants")
def list_participants():
    # Each participant has their own human_<id>.json file in data/.
    os.makedirs(DATA_DIR, exist_ok=True)
    participants = []
    for fname in sorted(os.listdir(DATA_DIR)):
        if not fname.startswith("human_") or not fname.endswith(".json"):
            continue
        name = fname[len("human_"):-len(".json")]
        fpath = os.path.join(DATA_DIR, fname)
        try:
            with open(fpath, "r") as f:
                d = json.load(f)
            games = d.get("games", [])
            game_count = len(games)
            feedback_count = sum(1 for g in games if g.get("feedback"))
            last_updated = d.get("last_updated")
        except (json.JSONDecodeError, IOError):
            game_count = 0
            feedback_count = 0
            last_updated = None
        participants.append({
            "name": name,
            "filename": fname,
            "game_count": game_count,
            "feedback_count": feedback_count,
            "last_updated": last_updated,
        })
    return jsonify(participants)


@app.route("/api/study/participants", methods=["POST"])
def create_participant():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Name is required"}), 400
    safe_name = _re.sub(r'[^A-Za-z0-9_-]', '_', name)
    fname = f"human_{safe_name}.json"
    path = _resolve_data_path(fname)
    if os.path.exists(path):
        return jsonify({"error": f"Participant '{safe_name}' already exists"}), 409
    _save_data(path, {"games": [], "summary": {"batches": []}, "last_updated": None})
    return jsonify({"ok": True, "name": safe_name, "filename": fname})


@app.route("/api/study/participants", methods=["DELETE"])
def delete_participant():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Name is required"}), 400
    safe_name = _re.sub(r'[^A-Za-z0-9_-]', '_', name)
    fname = f"human_{safe_name}.json"
    path = _resolve_data_path(fname)
    if not os.path.exists(path):
        return jsonify({"error": "Participant not found"}), 404
    os.remove(path)
    return jsonify({"ok": True})


@app.route("/api/merge-files", methods=["POST"])
def merge_files():
    data = request.get_json(force=True)
    files = data.get("files", [])
    output = (data.get("output") or "").strip()
    if len(files) < 2:
        return jsonify({"error": "Select at least 2 files to merge"}), 400
    if not output:
        return jsonify({"error": "Output filename is required"}), 400

    safe_output = _re.sub(r'[^A-Za-z0-9_.-]', '_', output)
    if not safe_output.endswith(".json"):
        safe_output += ".json"

    merged_games = []
    merged_batches = []
    source_participants = []

    for fname in files:
        path = _resolve_data_path(fname)
        if not os.path.exists(path):
            continue
        d = _load_data(path)
        for g in d.get("games", []):
            merged_games.append(g)
        merged_batches.extend(d.get("summary", {}).get("batches", []))
        pname = fname.replace("human_", "").replace(".json", "")
        if fname.startswith("human_") and pname not in source_participants:
            source_participants.append(pname)

    for i, g in enumerate(merged_games, 1):
        g["game_id"] = str(i)

    merged = {
        "games": merged_games,
        "summary": {
            "batches": merged_batches,
            "source_participants": source_participants,
        },
        "last_updated": None,
    }
    out_path = _resolve_data_path(safe_output)
    _save_data(out_path, merged)

    return jsonify({
        "ok": True,
        "filename": safe_output,
        "game_count": len(merged_games),
        "participant_count": len(source_participants),
    })


def _set_agent_time_limit(agent, time_limit):
    # Both GA and RHEA read self.time_limit to bound their inner search.
    if hasattr(agent, 'time_limit'):
        agent.time_limit = time_limit


def _agent_step_with_timeout(agent, board, player, opponent, time_limit):
    # Call agent.step() but give up after time_limit + 1s so a misbehaving
    # agent can't stall the whole run.
    _set_agent_time_limit(agent, time_limit)
    board_copy = deepcopy(board)
    executor = ThreadPoolExecutor(max_workers=1)
    safety_timeout = time_limit + 1.0

    start_t = time.time()
    future = executor.submit(agent.step, board_copy, player, opponent)
    try:
        move_pos = future.result(timeout=safety_timeout)
        elapsed = time.time() - start_t
        executor.shutdown(wait=False)
        return move_pos, elapsed, False
    except FuturesTimeoutError:
        elapsed = time.time() - start_t
        executor.shutdown(wait=False)
        return None, elapsed, True
    except Exception:
        elapsed = time.time() - start_t
        traceback.print_exc()
        executor.shutdown(wait=False)
        return None, elapsed, False


def _run_vrun(run_id, games, target_file=None):
    # Run a batch of AI vs AI games inside this process and push board
    # states to the SSE queue as they happen.
    q = runs[run_id]["queue"]
    data_path = _resolve_data_path(target_file) if target_file else DATA_FILE

    try:
        _existing = _load_data(data_path)
        next_id = next_game_id(_existing["games"])
        game_global_num = 0
        total_global = sum(g.get("runs", 1) for g in games)

        for entry in games:
            agent1_name = entry["agent1"]
            agent2_name = entry["agent2"]
            num_runs = entry.get("runs", 1)
            time_limit_p1 = entry.get("time_limit_p1", 0)
            time_limit_p2 = entry.get("time_limit_p2", 0)
            matchup = canonical_matchup(agent1_name, agent2_name)

            tl_parts = []
            if time_limit_p1 > 0:
                tl_parts.append(f"P1:{time_limit_p1}s")
            if time_limit_p2 > 0:
                tl_parts.append(f"P2:{time_limit_p2}s")
            tl_info = f", {' '.join(tl_parts)}/move" if tl_parts else ""
            q.put({"type": "output",
                   "text": f"Matchup: {agent1_name} vs {agent2_name}  "
                           f"({num_runs} game{'s' if num_runs > 1 else ''}"
                           f"{tl_info})"})

            for game_num in range(1, num_runs + 1):
                game_global_num += 1

                # Time limits follow the agent, not the position
                if game_num % 2 == 0:
                    p1_name, p2_name = agent2_name, agent1_name
                    tl_p1, tl_p2 = time_limit_p2, time_limit_p1
                else:
                    p1_name, p2_name = agent1_name, agent2_name
                    tl_p1, tl_p2 = time_limit_p1, time_limit_p2

                agent1_inst = AGENT_REGISTRY[p1_name]()
                agent2_inst = AGENT_REGISTRY[p2_name]()

                board = init_board()
                current_player = 1
                p1_times, p2_times = [], []
                p1c = int(np.count_nonzero(board == 1))
                p2c = int(np.count_nonzero(board == 2))
                score_progression = [[p1c, p2c]]
                move_count = 0

                game_start_evt = {
                    "type": "game_start",
                    "game_num": game_global_num,
                    "total_games": total_global,
                    "agent1": p1_name,
                    "agent2": p2_name,
                    "board": _board_to_list(board),
                    "score": {"player_1": p1c, "player_2": p2c},
                    "time_limit_p1": tl_p1,
                    "time_limit_p2": tl_p2,
                }
                q.put(game_start_evt)

                tl_labels = []
                if tl_p1 > 0:
                    tl_labels.append(f"P1:{tl_p1}s")
                if tl_p2 > 0:
                    tl_labels.append(f"P2:{tl_p2}s")
                tl_label = (f" [{' '.join(tl_labels)}/move]"
                            if tl_labels else "")
                q.put({"type": "output",
                       "text": f"  Game {game_num}/{num_runs}: "
                               f"{p1_name} (Black) vs {p2_name} (White)"
                               f"{tl_label}"})

                while True:
                    opponent = 2 if current_player == 1 else 1
                    ended, s1, s2 = check_endgame(
                        board, current_player, opponent)
                    if ended:
                        break

                    valid = get_valid_moves(board, current_player)
                    if not valid:
                        current_player = opponent
                        continue

                    agent = agent1_inst if current_player == 1 else agent2_inst
                    cur_agent_name = (p1_name if current_player == 1
                                      else p2_name)
                    cur_time_limit = (tl_p1 if current_player == 1
                                      else tl_p2)

                    timed_out_move = False
                    if cur_time_limit > 0:
                        move_pos, elapsed, timed_out_move = \
                            _agent_step_with_timeout(
                                agent, board, current_player, opponent,
                                cur_time_limit)
                    else:
                        try:
                            start_t = time.time()
                            move_pos = agent.step(
                                deepcopy(board), current_player, opponent)
                            elapsed = time.time() - start_t
                        except Exception:
                            traceback.print_exc()
                            move_pos = None
                            elapsed = 0.0

                    if (move_pos is None
                            or count_capture(
                                board, move_pos, current_player) == 0):
                        move_pos = random_move(board, current_player)
                        if timed_out_move:
                            q.put({"type": "output",
                                   "text": f"  [time] {cur_agent_name} exceeded "
                                           f"{cur_time_limit}s limit "
                                           f"({elapsed:.2f}s) - random move"})

                    if current_player == 1:
                        p1_times.append(round(elapsed, 6))
                    else:
                        p2_times.append(round(elapsed, 6))

                    if move_pos:
                        execute_move(board, move_pos, current_player)

                    p1c = int(np.count_nonzero(board == 1))
                    p2c = int(np.count_nonzero(board == 2))
                    score_progression.append([p1c, p2c])
                    move_count += 1

                    board_evt = {
                        "type": "board_update",
                        "board": _board_to_list(board),
                        "move": list(move_pos) if move_pos else None,
                        "player": current_player,
                        "agent_name": cur_agent_name,
                        "score": {"player_1": p1c, "player_2": p2c},
                        "move_count": move_count,
                    }
                    if tl_p1 > 0 or tl_p2 > 0:
                        board_evt["move_time"] = round(elapsed, 3)
                    q.put(board_evt)

                    pause = max(0, 0.4 - elapsed)
                    if pause > 0:
                        time.sleep(pause)

                    current_player = opponent

                p1c = int(np.count_nonzero(board == 1))
                p2c = int(np.count_nonzero(board == 2))

                winner = (p1_name if p1c > p2c
                          else (p2_name if p2c > p1c else "draw"))

                game_record = {
                    "game_id": str(next_id),
                    "timestamp": datetime.datetime.now().isoformat(),
                    "matchup": matchup,
                    "player_1_agent": p1_name,
                    "player_2_agent": p2_name,
                    "player_1_score": p1c,
                    "player_2_score": p2c,
                    "winner": winner,
                    "board_size": BOARD_SIZE,
                    "total_moves": len(p1_times) + len(p2_times),
                    "player_1_times": p1_times,
                    "player_2_times": p2_times,
                    "player_1_avg_time": round(
                        float(np.mean(p1_times)) if p1_times else 0, 6),
                    "player_2_avg_time": round(
                        float(np.mean(p2_times)) if p2_times else 0, 6),
                    "player_1_max_time": round(
                        float(np.max(p1_times)) if p1_times else 0, 6),
                    "player_2_max_time": round(
                        float(np.max(p2_times)) if p2_times else 0, 6),
                    "score_progression": score_progression,
                    "game_mode": "ai_vs_ai_vrun",
                    "time_limit_p1": tl_p1 if tl_p1 > 0 else None,
                    "time_limit_p2": tl_p2 if tl_p2 > 0 else None,
                }
                next_id += 1

                all_data = _load_data(data_path)
                all_data["games"].append(game_record)
                _save_data(data_path, all_data)

                w_label = ("Draw" if winner == "draw"
                           else winner + " wins!")
                q.put({"type": "output",
                       "text": f"  Result: {p1_name} {p1c} - "
                               f"{p2c} {p2_name}  ->  {w_label}"})

                game_end_evt = {
                    "type": "game_end",
                    "game_num": game_global_num,
                    "total_games": total_global,
                    "agent1": p1_name,
                    "agent2": p2_name,
                    "score": {"player_1": p1c, "player_2": p2c},
                    "winner": winner,
                    "board": _board_to_list(board),
                    "total_moves": len(p1_times) + len(p2_times),
                    "p1_avg_time": round(
                        float(np.mean(p1_times)) if p1_times else 0, 6),
                    "p2_avg_time": round(
                        float(np.mean(p2_times)) if p2_times else 0, 6),
                    "time_limit_p1": tl_p1,
                    "time_limit_p2": tl_p2,
                }
                q.put(game_end_evt)

                if game_global_num < total_global:
                    time.sleep(3)

        # Record batch summaries
        all_data = _load_data(data_path)
        for entry in games:
            matchup_label = f"{entry['agent1']} vs {entry['agent2']}"
            batch_entry = {
                "matchups": [matchup_label],
                "runs_per_matchup": entry.get("runs", 1),
                "total_games": entry.get("runs", 1),
                "timestamp": datetime.datetime.now().isoformat(),
            }
            tlp1 = entry.get("time_limit_p1", 0)
            tlp2 = entry.get("time_limit_p2", 0)
            if tlp1 > 0:
                batch_entry["time_limit_p1"] = tlp1
            if tlp2 > 0:
                batch_entry["time_limit_p2"] = tlp2
            all_data["summary"]["batches"].append(batch_entry)
        _save_data(data_path, all_data)

        q.put({"type": "done", "code": 0,
               "target_file": os.path.basename(data_path)})
    except Exception as exc:
        q.put({"type": "error", "text": str(exc)})
    finally:
        runs[run_id]["done"] = True


@app.route("/api/run", methods=["POST"])
def start_run():
    # Body: {"games": [{"agent1", "agent2", "runs"}, ...], "vrun": bool}
    # Returns {"run_id": str, "target_file": str}.
    data = request.get_json(force=True)
    games = data.get("games", [])
    vrun = data.get("vrun", False)
    target_file = data.get("target_file", None)  # filename in data/

    if not games:
        return jsonify({"error": "No games specified"}), 400

    # Resolve the target path upfront so we can return it
    if target_file:
        resolved_path = _resolve_data_path(target_file)
    else:
        resolved_path = _resolve_data_path()
    resolved_name = os.path.basename(resolved_path)
    if not os.path.exists(resolved_path):
        _save_data(resolved_path, {
            "games": [], "summary": {"batches": []}, "last_updated": None
        })

    run_id = uuid.uuid4().hex[:8]
    q: queue.Queue = queue.Queue()
    runs[run_id] = {"queue": q, "process": None, "done": False}

    if vrun:
        thread = threading.Thread(
            target=_run_vrun, args=(run_id, games, resolved_name),
            daemon=True)
    else:
        def _run():
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            last_code = 0
            try:
                for entry in games:
                    matchup = f"{entry['agent1']}:{entry['agent2']}"
                    num_runs = str(entry.get("runs", 1))
                    tl_p1 = entry.get("time_limit_p1", 0)
                    tl_p2 = entry.get("time_limit_p2", 0)

                    cmd = [
                        sys.executable, "-u",
                        os.path.join(STATS_DIR, "collect_stats.py"),
                        "--runs", num_runs,
                        "--output", resolved_name,
                        "--matchups", matchup,
                    ]
                    if tl_p1 and int(tl_p1) > 0:
                        cmd += ["--time-limit-p1", str(tl_p1)]
                    if tl_p2 and int(tl_p2) > 0:
                        cmd += ["--time-limit-p2", str(tl_p2)]

                    proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                        cwd=PROJECT_ROOT,
                        env=env,
                    )
                    runs[run_id]["process"] = proc

                    for line in iter(proc.stdout.readline, ""):
                        q.put({"type": "output", "text": line.rstrip("\n")})

                    proc.wait()
                    if proc.returncode != 0:
                        last_code = proc.returncode
                        break

                q.put({"type": "done", "code": last_code,
                       "target_file": resolved_name})
            except Exception as exc:
                q.put({"type": "error", "text": str(exc)})
            finally:
                runs[run_id]["done"] = True

        thread = threading.Thread(target=_run, daemon=True)

    thread.start()

    return jsonify({"run_id": run_id, "target_file": resolved_name})


@app.route("/api/stream/<run_id>")
def stream(run_id):
    # SSE endpoint that streams console output for one run.
    if run_id not in runs:
        return jsonify({"error": "Run not found"}), 404

    def generate():
        q = runs[run_id]["queue"]
        while True:
            try:
                msg = q.get(timeout=30)
                yield f"data: {json.dumps(msg)}\n\n"
                if msg.get("type") in ("done", "error"):
                    break
            except queue.Empty:
                yield f"data: {json.dumps({'type': 'heartbeat'})}\n\n"

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# Play vs AI API

def _board_to_list(board):
    return board.tolist()


def _get_valid_moves_list(board, player):
    return [list(m) for m in get_valid_moves(board, player)]


def _save_play_game(session):
    p1_times = session["p1_times"]
    p2_times = session["p2_times"]

    s1 = session["final_scores"][0]
    s2 = session["final_scores"][1]

    human_side = session["human_player"]
    agent_name = session["agent_name"]
    p1_agent = "human_player" if human_side == 1 else agent_name
    p2_agent = agent_name if human_side == 1 else "human_player"

    winner_val = p1_agent if s1 > s2 else (p2_agent if s2 > s1 else "draw")

    if session.get("study") and session.get("participant_id"):
        safe_pid = _re.sub(r'[^A-Za-z0-9_-]', '_', session["participant_id"])
        fname = f"human_{safe_pid}.json"
    elif session.get("study"):
        fname = "rq4_study.json"
    else:
        fname = "play_games.json"
    play_data_path = _resolve_data_path(fname)
    all_data = _load_data(play_data_path)
    gid = next_game_id(all_data["games"])

    game_record = {
        "game_id": str(gid),
        "timestamp": datetime.datetime.now().isoformat(),
        "matchup": canonical_matchup(p1_agent, p2_agent),
        "player_1_agent": p1_agent,
        "player_2_agent": p2_agent,
        "player_1_score": int(s1),
        "player_2_score": int(s2),
        "winner": winner_val,
        "board_size": session["board_size"],
        "total_moves": len(p1_times) + len(p2_times),
        "player_1_times": [round(t, 6) for t in p1_times],
        "player_2_times": [round(t, 6) for t in p2_times],
        "player_1_avg_time": round(float(np.mean(p1_times)) if p1_times else 0, 6),
        "player_2_avg_time": round(float(np.mean(p2_times)) if p2_times else 0, 6),
        "player_1_max_time": round(float(np.max(p1_times)) if p1_times else 0, 6),
        "player_2_max_time": round(float(np.max(p2_times)) if p2_times else 0, 6),
        "score_progression": session["score_progression"],
        "game_mode": "human_vs_ai",
    }

    if session.get("study"):
        game_record["study"] = True
        game_record["participant_id"] = session.get("participant_id")
        game_record["true_agent"] = agent_name
        game_record["feedback"] = session.get("feedback")

    all_data["games"].append(game_record)

    batch_entry = {
        "matchups": [canonical_matchup(p1_agent, p2_agent)],
        "runs_per_matchup": 1,
        "total_games": 1,
        "timestamp": datetime.datetime.now().isoformat(),
    }
    all_data["summary"]["batches"].append(batch_entry)
    _save_data(play_data_path, all_data)

    return game_record


def _pick_study_agent(participant_file):
    # Game 1 is a coin flip between GA and RHEA, game 2 is whichever wasn't
    # picked the first time, anything after that is random again.
    history = _load_data(participant_file)
    past = [g.get("true_agent") for g in history.get("games", [])
            if g.get("true_agent")]

    if len(past) == 0:
        return random.choice(["genetic_agent", "rhea_agent"])
    if len(past) == 1:
        first = past[0]
        return "rhea_agent" if first == "genetic_agent" else "genetic_agent"
    return random.choice(["genetic_agent", "rhea_agent"])


@app.route("/api/play/new", methods=["POST"])
def play_new():
    # Body: {"agent": str, "human_player": 1|2}
    # Returns the initial game state plus an ai_move when the AI plays first.
    data = request.get_json(force=True)
    study_mode = data.get("study", False)
    participant_id = data.get("participant_id", None)
    human_player = int(data.get("human_player", 1))

    if study_mode:
        if not participant_id:
            return jsonify({"error": "Participant ID is required for study mode"}), 400
        safe_pid = _re.sub(r'[^A-Za-z0-9_-]', '_', participant_id)
        participant_file = os.path.join(DATA_DIR, f"human_{safe_pid}.json")
        if not os.path.exists(participant_file):
            return jsonify({"error": f"Participant '{participant_id}' not found. Please register via the Study Management page."}), 403
        agent_name = _pick_study_agent(participant_file)
    else:
        agent_name = data.get("agent")

    if agent_name not in AVAILABLE_AGENTS:
        return jsonify({"error": f"Unknown agent: {agent_name}"}), 400
    if human_player not in (1, 2):
        return jsonify({"error": "human_player must be 1 or 2"}), 400

    board = init_board()
    agent_cls = AGENT_REGISTRY[agent_name]
    agent_instance = agent_cls()

    if study_mode and hasattr(agent_instance, 'time_limit'):
        agent_instance.time_limit = 1.0

    session_id = uuid.uuid4().hex[:10]
    p1c = int(np.count_nonzero(board == 1))
    p2c = int(np.count_nonzero(board == 2))

    session = {
        "board": board,
        "agent": agent_instance,
        "agent_name": agent_name,
        "human_player": human_player,
        "ai_player": 2 if human_player == 1 else 1,
        "current_player": 1,  # Othello always starts with Black to move
        "board_size": BOARD_SIZE,
        "p1_times": [],
        "p2_times": [],
        "score_progression": [[p1c, p2c]],
        "final_scores": None,
        "ended": False,
        "created_at": time.time(),
        "move_start_time": None,
        "study": study_mode,
        "participant_id": participant_id,
        "feedback": None,
    }
    play_sessions[session_id] = session

    resp = _build_state_response(session_id, session)

    if session["current_player"] == session["ai_player"]:
        ai_result = _do_ai_turn(session_id, session)
        resp = _build_state_response(session_id, session)
        resp["ai_move"] = ai_result.get("ai_move")

    return jsonify(resp)


@app.route("/api/play/move", methods=["POST"])
def play_move():
    data = request.get_json(force=True)
    sid = data.get("session_id")
    row = int(data.get("row", -1))
    col = int(data.get("col", -1))

    if sid not in play_sessions:
        return jsonify({"error": "Session not found"}), 404

    session = play_sessions[sid]

    if session["ended"]:
        return jsonify({"error": "Game already ended"}), 400

    if session["current_player"] != session["human_player"]:
        return jsonify({"error": "Not your turn"}), 400

    board = session["board"]
    player = session["current_player"]

    if count_capture(board, (row, col), player) == 0:
        return jsonify({"error": "Invalid move"}), 400

    human_time = data.get("time_taken", 0.5)
    execute_move(board, (row, col), player)

    if player == 1:
        session["p1_times"].append(round(float(human_time), 6))
    else:
        session["p2_times"].append(round(float(human_time), 6))

    p1c = int(np.count_nonzero(board == 1))
    p2c = int(np.count_nonzero(board == 2))
    session["score_progression"].append([p1c, p2c])

    session["current_player"] = 2 if player == 1 else 1

    ended, s1, s2 = check_endgame(board, session["current_player"],
                                   2 if session["current_player"] == 1 else 1)
    if ended:
        session["ended"] = True
        session["final_scores"] = (int(s1), int(s2))
        game_record = _save_play_game(session)
        resp = _build_state_response(sid, session)
        resp["game_record"] = game_record
        return jsonify(resp)

    ai_player = session["current_player"]
    valid = get_valid_moves(board, ai_player)
    if not valid:
        # No moves for the AI -- pass the turn back to the human.
        session["current_player"] = 2 if ai_player == 1 else 1
        ended2, s1, s2 = check_endgame(board, session["current_player"],
                                        2 if session["current_player"] == 1 else 1)
        if ended2:
            session["ended"] = True
            session["final_scores"] = (int(s1), int(s2))
            game_record = _save_play_game(session)
            resp = _build_state_response(sid, session)
            resp["game_record"] = game_record
            resp["ai_passed"] = True
            return jsonify(resp)
        resp = _build_state_response(sid, session)
        resp["ai_passed"] = True
        return jsonify(resp)

    ai_result = _do_ai_turn(sid, session)
    resp = _build_state_response(sid, session)
    resp["ai_move"] = ai_result.get("ai_move")

    if session["ended"]:
        resp["game_record"] = ai_result.get("game_record")

    # In Othello a player might have to pass several turns in a row when
    # they have no legal move, so keep cycling until the human has one.
    pass_count = 0
    while not session["ended"]:
        human_valid = get_valid_moves(board, session["current_player"])
        if human_valid:
            break

        resp["human_must_pass"] = True
        pass_count += 1
        session["current_player"] = session["ai_player"]

        ended_chk, s1, s2 = check_endgame(
            board, session["current_player"],
            2 if session["current_player"] == 1 else 1)
        if ended_chk:
            session["ended"] = True
            session["final_scores"] = (int(s1), int(s2))
            game_record = _save_play_game(session)
            resp = _build_state_response(sid, session)
            resp["game_record"] = game_record
            break

        ai_extra = _do_ai_turn(sid, session)
        resp = _build_state_response(sid, session)
        resp["human_must_pass"] = True
        resp["ai_move"] = ai_extra.get("ai_move")
        if session["ended"]:
            resp["game_record"] = ai_extra.get("game_record")
            break

        if pass_count > 30:
            break

    return jsonify(resp)


@app.route("/api/play/pass", methods=["POST"])
def play_pass():
    # Human has no legal move; pass and let the AI play.
    data = request.json or {}
    sid = data.get("session_id")
    if not sid or sid not in play_sessions:
        return jsonify({"error": "Session not found"}), 404
    session = play_sessions[sid]
    if session["ended"]:
        return jsonify(_build_state_response(sid, session))

    board = session["board"]
    human_valid = get_valid_moves(board, session["current_player"])
    if human_valid:
        return jsonify({"error": "You have valid moves - cannot pass"}), 400

    resp = {"human_must_pass": True}
    session["current_player"] = session["ai_player"]

    # Run the AI until the human can move again or the game ends.
    pass_count = 0
    while not session["ended"]:
        ended_chk, s1, s2 = check_endgame(
            board, session["current_player"],
            2 if session["current_player"] == 1 else 1)
        if ended_chk:
            session["ended"] = True
            session["final_scores"] = (int(s1), int(s2))
            game_record = _save_play_game(session)
            resp = _build_state_response(sid, session)
            resp["game_record"] = game_record
            resp["human_must_pass"] = True
            break

        ai_result = _do_ai_turn(sid, session)
        resp = _build_state_response(sid, session)
        resp["human_must_pass"] = True
        resp["ai_move"] = ai_result.get("ai_move")
        if session["ended"]:
            resp["game_record"] = ai_result.get("game_record")
            break

        human_valid = get_valid_moves(board, session["current_player"])
        if human_valid:
            break

        session["current_player"] = session["ai_player"]
        pass_count += 1
        if pass_count > 30:
            break

    return jsonify(resp)


@app.route("/api/play/study/feedback", methods=["POST"])
def study_feedback():
    data = request.get_json(force=True)
    sid = data.get("session_id")

    if not sid or sid not in play_sessions:
        return jsonify({"error": "Session not found"}), 404

    session = play_sessions[sid]
    if not session.get("study"):
        return jsonify({"error": "Not a study session"}), 400

    feedback = {
        "difficulty": data.get("difficulty"),
        "aggressiveness": data.get("aggressiveness"),
        "predictability": data.get("predictability"),
        "intelligence": data.get("intelligence"),
        "enjoyment": data.get("enjoyment"),
        "style_description": data.get("style_description", ""),
    }
    session["feedback"] = feedback

    pid = session.get("participant_id")
    if pid:
        safe_pid = _re.sub(r'[^A-Za-z0-9_-]', '_', pid)
        fname = f"human_{safe_pid}.json"
    else:
        fname = "rq4_study.json"
    data_path = _resolve_data_path(fname)
    all_data = _load_data(data_path)
    for g in reversed(all_data["games"]):
        if g.get("game_id") == str(session.get("_saved_game_id", "")):
            g["feedback"] = feedback
            break
    else:
        for g in reversed(all_data["games"]):
            if (g.get("participant_id") == session.get("participant_id")
                    and g.get("feedback") is None):
                g["feedback"] = feedback
                break
    _save_data(data_path, all_data)

    return jsonify({"ok": True})


@app.route("/api/play/study/end-survey", methods=["POST"])
def study_end_survey():
    data = request.get_json(force=True)
    pid = data.get("participant_id", "")
    if not pid:
        return jsonify({"error": "Participant ID is required"}), 400

    safe_pid = _re.sub(r'[^A-Za-z0-9_-]', '_', pid)
    fname = f"human_{safe_pid}.json"
    data_path = _resolve_data_path(fname)
    if not os.path.exists(data_path):
        return jsonify({"error": "Participant not found"}), 404

    all_data = _load_data(data_path)
    all_data["end_of_study_survey"] = {
        "experience": data.get("experience"),
        "preference": data.get("preference"),
        "challenge": data.get("challenge"),
        "differences": data.get("differences", ""),
        "comments": data.get("comments", ""),
        "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    _save_data(data_path, all_data)

    return jsonify({"ok": True})


@app.route("/api/play/state/<session_id>")
def play_state(session_id):
    if session_id not in play_sessions:
        return jsonify({"error": "Session not found"}), 404
    session = play_sessions[session_id]
    return jsonify(_build_state_response(session_id, session))


def _build_state_response(sid, session):
    board = session["board"]
    cp = session["current_player"]
    p1c = int(np.count_nonzero(board == 1))
    p2c = int(np.count_nonzero(board == 2))

    valid = []
    if not session["ended"] and cp == session["human_player"]:
        valid = _get_valid_moves_list(board, cp)

    display_name = ("AI Opponent" if session.get("study")
                     else session["agent_name"])

    return {
        "session_id": sid,
        "board": _board_to_list(board),
        "human_player": session["human_player"],
        "ai_player": session["ai_player"],
        "agent_name": display_name,
        "current_player": cp,
        "valid_moves": valid,
        "score": {"player_1": p1c, "player_2": p2c},
        "ended": session["ended"],
        "final_scores": session["final_scores"],
        "board_size": session["board_size"],
        "study": session.get("study", False),
    }


def _do_ai_turn(sid, session):
    board = session["board"]
    ai_player = session["ai_player"]
    opponent = session["human_player"]
    result = {}

    try:
        start_t = time.time()
        move_pos = session["agent"].step(deepcopy(board), ai_player, opponent)
        elapsed = time.time() - start_t

        if count_capture(board, move_pos, ai_player) == 0:
            move_pos = random_move(board, ai_player)
    except Exception:
        traceback.print_exc()
        move_pos = random_move(board, ai_player)
        elapsed = 0.0

    if move_pos is not None:
        execute_move(board, move_pos, ai_player)
        result["ai_move"] = list(move_pos)
    else:
        result["ai_move"] = None

    if ai_player == 1:
        session["p1_times"].append(round(elapsed, 6))
    else:
        session["p2_times"].append(round(elapsed, 6))

    p1c = int(np.count_nonzero(board == 1))
    p2c = int(np.count_nonzero(board == 2))
    session["score_progression"].append([p1c, p2c])

    session["current_player"] = opponent

    ended, s1, s2 = check_endgame(board, session["current_player"],
                                   2 if session["current_player"] == 1 else 1)
    if ended:
        session["ended"] = True
        session["final_scores"] = (int(s1), int(s2))
        game_record = _save_play_game(session)
        result["game_record"] = game_record

    return result


def _cleanup_old_runs(max_age=600):
    # Drop finished runs that are older than max_age seconds.
    now = time.time()
    to_delete = [
        rid for rid, info in runs.items()
        if info["done"] and info.get("finished_at", now) + max_age < now
    ]
    for rid in to_delete:
        del runs[rid]


if __name__ == "__main__":
    print("=" * 50)
    print("  Othello AI - Statistics Server")
    print("=" * 50)
    print(f"  Dashboard : http://localhost:8080/")
    print(f"  Runner    : http://localhost:8080/runner")
    print(f"  Play vs AI: http://localhost:8080/play")
    print(f"  Study Mgmt: http://localhost:8080/study")
    print("=" * 50)
    app.run(host="0.0.0.0", port=8080, debug=True, threaded=True)
