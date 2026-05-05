# Comparing Genetic Algorithms and Rolling Horizon Evolutionary Algorithms for Othello Agent Optimisation

**6CCS3PRJ Final Year Individual Project**
King's College London, BSc Computer Science with Management

- **Author:** Ali Fakhroo (K22050317)
- **Supervisor:** Josh Murphy
- **Submission:** April 2026

This repository contains the source code, experiment infrastructure, and supporting tools developed for the dissertation. It includes implementations of a Genetic Algorithm (GA) agent and a Rolling Horizon Evolutionary Algorithm (RHEA) agent for Othello, an automated experiment runner, a Flask web dashboard for interactive analysis, and a blinded human-study interface.

The Othello game engine (board representation, move generation, move execution, endgame detection) is adopted from the open-source [AI-Othello-Player](https://github.com/atreyi1405/AI-Othello-Player) framework under its MIT licence. All evolutionary agents, baseline opponents, experiment infrastructure, web interface, and statistical analysis tools were implemented by the author.

> **Submission repository:** <https://github.com/ayf2/Othello_EA.git>

---

## 1. Requirements

- **Python 3.8 or later** (developed and tested with Python 3.13)
- **pip**
- A modern web browser (for the dashboard, experiment runner, and human-play interface)

Python dependencies are listed in `requirements.txt`:

- click
- flask
- matplotlib
- numpy
- pytest
- scipy
- tqdm

---

## 2. Installation

From the project root:

```bash
python3 -m venv env
source env/bin/activate          # macOS / Linux
# .\env\Scripts\activate         # Windows PowerShell

pip install -r requirements.txt
```

---

## 3. Running the Tool

### 3.1 Single Game (CLI Simulator)

Play one game between two registered agents and print moves to the console:

```bash
python simulator.py --player_1 genetic_agent --player_2 rhea_agent
```

Available agents: `genetic_agent`, `rhea_agent`, `minimax_agent`, `random_agent`, `human_agent`.

Add `--display` to open a Matplotlib visualisation of the board.

### 3.2 Web Dashboard, Experiment Runner, and Human Play

Start the Flask server:

```bash
python statistics/server.py
```

Then open a browser at the corresponding page:

| Page | URL |
|---|---|
| Dashboard (results explorer) | <http://localhost:8080> |
| Experiment runner | <http://localhost:8080/runner> |
| Play vs AI (free play) | <http://localhost:8080/play> |
| Human study management | <http://localhost:8080/study> |

On a fresh install, the dashboard's file selector lists every JSON in `statistics/data/`. Opening `rq1_demo.json` or `rq3_demo.json` shows worked examples of the RQ1 and RQ3 charts straight away (3 games per matchup, ~1.5 MB each); the human-study files are also loadable individually. The aggregated `rq1_summary.json` / `rq3_summary.json` files are not dashboard-renderable on their own (they hold pre-computed summary statistics rather than per-game records); they are intended for direct inspection to verify the exact numbers reported in the dissertation.

### 3.3 Automated Experiments (Reproducing Dissertation Results)

All experiments use a fixed random seed (`--seed 42`) for reproducibility. Per-game results are written to `statistics/data/<output>.json`.

#### General command format

```bash
python statistics/collect_stats.py \
    --runs <N>                          # number of games per matchup
    --seed 42                           # random seed (use 42 to reproduce)
    --matchups <p1>:<p2> [<p1>:<p2> …]  # one or more agent matchups
    --time-limit-p1 <seconds>           # per-move budget for player 1
    [--time-limit-p2 <seconds>]         # optional; only for head-to-head EA matchups
    [--minimax-depth <1|3|5>]           # only when minimax_agent is involved
    -o <output_name>                    # appends to statistics/data/<output_name>.json
```

Available agent identifiers (for `--matchups`): `genetic_agent`, `rhea_agent`, `minimax_agent`, `random_agent`.

#### RQ1 — Budget sweep (1,200 games)

For each budget in `0.25s, 0.50s, 1.00s, 2.00s`, run three commands:

```bash
# (A) GA vs RHEA head-to-head (both timed)
python statistics/collect_stats.py --runs 30 --seed 42 \
    --matchups genetic_agent:rhea_agent \
    --time-limit-p1 0.25 --time-limit-p2 0.25 -o rq1

# (B) GA vs baselines (only GA timed)
python statistics/collect_stats.py --runs 30 --seed 42 \
    --matchups genetic_agent:random_agent genetic_agent:minimax_agent \
    --time-limit-p1 0.25 -o rq1

# (C) RHEA vs baselines (only RHEA timed)
python statistics/collect_stats.py --runs 30 --seed 42 \
    --matchups rhea_agent:random_agent rhea_agent:minimax_agent \
    --time-limit-p1 0.25 -o rq1
```

Repeat the three commands above with `--time-limit-p1` (and `--time-limit-p2` in the head-to-head case) set to `0.50`, `1.00`, and `2.00` respectively. Total: 12 commands ≈ 5–6 hours of CPU time.

#### RQ3 — Robustness (300 games)

Three commands at fixed budget 1.00 s, varying Minimax depth:

```bash
python statistics/collect_stats.py --runs 30 --seed 42 \
    --matchups genetic_agent:minimax_agent rhea_agent:minimax_agent \
    --time-limit-p1 1.00 --minimax-depth 1 -o rq3

python statistics/collect_stats.py --runs 30 --seed 42 \
    --matchups genetic_agent:minimax_agent rhea_agent:minimax_agent \
    --time-limit-p1 1.00 --minimax-depth 3 -o rq3

python statistics/collect_stats.py --runs 30 --seed 42 \
    --matchups genetic_agent:minimax_agent rhea_agent:minimax_agent \
    --time-limit-p1 1.00 --minimax-depth 5 -o rq3
```

Total: ≈ 1.5 hours of CPU time.

> The full RQ1 and RQ3 raw logs (`rq1.json` ~305 MB, `rq3.json` ~78 MB) are not included in the submission ZIP because of the 40 MB size limit. They can be regenerated from the commands above using the same random seeds, or downloaded separately if a link is provided alongside the submission. Compact aggregated summaries (`rq1_summary.json`, `rq3_summary.json`) containing per-matchup win rates and statistical summaries are included in the ZIP and are sufficient to reproduce all tables and figures in the report.
>
> Two smaller demonstration files are also bundled (`rq1_demo.json`, ~1.5 MB; `rq3_demo.json`, ~1.4 MB). These each contain 3 games per matchup (vs the full 30) and use the same random seed, so they reproduce the same trends as the full runs at a fraction of the size. They are the easiest way to see the dashboard render the RQ1 / RQ3 charts end-to-end without waiting for a full reproduction.

### 3.4 Statistical Analysis

After experiments are complete:

```bash
python statistics/stat_tests.py -f rq1 rq3
```

Test summaries are printed to stdout and written to `statistics/results/`.

### 3.5 Running the Test Suite

The unit tests live in `tests/` and run with `pytest` from the project root:

```bash
pytest tests/
```

The suite covers the game-logic helpers, the shared feature pipeline used by both evolutionary agents, and the numerical helpers in the statistical-analysis module. It finishes in under a second.

### 3.6 Running the Human Study

1. Start the Flask server (Section 3.2).
2. Open `http://localhost:8080/study`.
3. Add a participant — the system generates a unique blinded link of the form:

   ```
   http://localhost:8080/play?study=true&participant=P01
   ```

4. Distribute the link. Each participant plays two games (one against each agent, randomised order, agent identities hidden).
5. Per-game and end-of-study questionnaire responses are stored in `statistics/data/human_<PID>.json`.
6. Use the **Merge Data** button on the study page to combine all participant files for analysis.

---

## 4. Repository Layout

```
diss/
├── agents/
│   ├── agent.py              Base Agent class (shared feature pipeline)
│   ├── genetic_agent.py      GA agent (offline weight evolution + alpha-beta)
│   ├── RHEA_agent.py         RHEA agent (online action-sequence evolution)
│   ├── minimax_agent.py      Minimax baseline (alpha-beta, configurable depth)
│   ├── random_agent.py       Uniform-random baseline
│   ├── human_agent.py        CLI human player
│   └── __init__.py
├── statistics/
│   ├── collect_stats.py      Automated experiment runner
│   ├── server.py             Flask web server (dashboard / play / study)
│   ├── stat_tests.py         Wilcoxon, binomial, rank-biserial, Wilson CI
│   ├── index.html, runner.html, play.html, study.html
│   ├── js/, css/             Frontend
│   ├── data/                 Experiment results (JSON)
│   └── results/              Statistical test output
├── tests/                    pytest suite (helpers, features, stat_tests)
├── helpers.py                Game logic (move generation, execution)
├── world.py                  Game flow management
├── simulator.py              CLI game simulator
├── constants.py              Board size and configuration
├── store.py                  Agent registry decorator
├── game_utils.py, ui.py, utils.py  Framework utilities
├── requirements.txt
└── README.md
```

---

## 5. Reproducibility

All experiments were run with a fixed random seed (`--seed 42`) and a fixed per-move time budget (`--time-limit-p1`, `--time-limit-p2`). Re-running the commands listed in Section 3.3 on a comparable machine should reproduce the win-rate trends reported in the dissertation, although exact wall-clock outcomes may vary slightly with hardware because RHEA's number of evolved generations depends on per-move CPU throughput.

---

## 6. Licence and Attribution

- Original GA agent, RHEA agent, baseline opponents, experiment runner, statistical analysis, and web interface: © 2026 Ali Fakhroo, released under the MIT Licence for academic use.
- Underlying Othello game engine: AI-Othello-Player (atreyi1405, 2024), MIT Licence — see acknowledgement in the dissertation.
