"""
Statistical tests for the agent-comparison data.

For each (matchup, config) bucket we run:
  1. A Wilcoxon signed-rank test on the score margins (H0: median = 0).
  2. A two-sided binomial test on win rate (H0: p = 0.5).
  3. Rank-biserial correlation r as an effect size.
  4. A Wilson 95% confidence interval on the win rate.
  5. Bonferroni correction across the comparisons in each file.

Usage:
    python statistics/stat_tests.py                  # all files in data/
    python statistics/stat_tests.py -f rq1
    python statistics/stat_tests.py -f rq1 rq3
    python statistics/stat_tests.py --no-latex
"""

import json
import os
import sys
import math
import argparse
from collections import defaultdict

import numpy as np
from scipy import stats as sp

STATS_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(STATS_DIR, "data")
RESULTS_DIR = os.path.join(STATS_DIR, "results")

AGENT_PRIORITY = {
    "genetic_agent": 0,
    "rhea_agent": 1,
    "minimax_agent": 2,
    "random_agent": 3,
}


def fmt(name):
    return name.replace("_agent", "").replace("_", " ").title()


def wilson_ci(wins, n, z=1.96):
    # Wilson score interval, used because it copes better with small n than
    # the normal approximation.
    if n == 0:
        return 0.0, 0.0
    p = wins / n
    d = 1 + z ** 2 / n
    centre = (p + z ** 2 / (2 * n)) / d
    spread = z * math.sqrt((p * (1 - p) + z ** 2 / (4 * n)) / n) / d
    return max(0.0, centre - spread), min(1.0, centre + spread)


def rank_biserial(margins):
    """
    Effect size for the one-sample Wilcoxon. Rough scale:
      |r| < 0.1 negligible, < 0.3 small, < 0.5 medium, otherwise large.
    """
    d = np.array(margins, dtype=float)
    d = d[d != 0]
    if len(d) == 0:
        return 0.0
    ranks = sp.rankdata(np.abs(d))
    w_plus = float(np.sum(ranks[d > 0]))
    w_minus = float(np.sum(ranks[d < 0]))
    total = w_plus + w_minus
    if total == 0:
        return 0.0
    return (w_plus - w_minus) / total


def effect_label(r):
    a = abs(r)
    if a < 0.1:
        return "negligible"
    if a < 0.3:
        return "small"
    if a < 0.5:
        return "medium"
    return "large"


def focus_order(canonical_a, canonical_b):
    # We always report numbers from the perspective of one of the two
    # agents - GA/RHEA take precedence over the baseline opponents.
    pa = AGENT_PRIORITY.get(canonical_a, 99)
    pb = AGENT_PRIORITY.get(canonical_b, 99)
    if pa <= pb:
        return canonical_a, canonical_b, False
    return canonical_b, canonical_a, True


def analyse_group(games, focus_agent, opponent):
    margins = []
    f_wins, o_wins, draws = 0, 0, 0

    for g in games:
        if g["player_1_agent"] == focus_agent:
            margin = g["player_1_score"] - g["player_2_score"]
        else:
            margin = g["player_2_score"] - g["player_1_score"]
        margins.append(margin)

        if g["winner"] == focus_agent:
            f_wins += 1
        elif g["winner"] == opponent:
            o_wins += 1
        else:
            draws += 1

    n = len(games)
    m = np.array(margins, dtype=float)
    win_rate = f_wins / n if n > 0 else 0
    ci = wilson_ci(f_wins, n)

    # Wilcoxon signed-rank test, H0: median margin = 0.
    nonzero = m[m != 0]
    if len(nonzero) >= 2:
        try:
            w_stat, w_p = sp.wilcoxon(nonzero, alternative="two-sided")
        except Exception:
            w_stat, w_p = None, None
    else:
        w_stat, w_p = None, None

    # Binomial test on decisive games only, H0: P(focus wins) = 0.5.
    decisive = f_wins + o_wins
    if decisive > 0:
        b_p = sp.binomtest(f_wins, decisive, 0.5, alternative="two-sided").pvalue
    else:
        b_p = None

    r = rank_biserial(margins)

    return {
        "focus": focus_agent,
        "opponent": opponent,
        "n": n,
        "f_wins": f_wins,
        "o_wins": o_wins,
        "draws": draws,
        "win_rate": win_rate,
        "ci": ci,
        "mean_margin": float(np.mean(m)),
        "median_margin": float(np.median(m)),
        "sd_margin": float(np.std(m, ddof=1)) if n > 1 else 0.0,
        "w_stat": w_stat,
        "w_p": w_p,
        "b_p": b_p,
        "r": r,
        "r_label": effect_label(r),
    }


def detect_grouping(data):
    # Group by minimax depth if multiple depths show up, otherwise by
    # the per-move time budget.
    depths = {g.get("minimax_depth")
              for g in data["games"] if g.get("minimax_depth") is not None}
    if len(depths) > 1:
        return "depth"
    budgets = set()
    for g in data["games"]:
        b = max(g.get("time_limit_p1") or 0, g.get("time_limit_p2") or 0)
        budgets.add(b)
    if len(budgets) > 1:
        return "budget"
    return "budget"


def group_games(data, mode):
    groups = defaultdict(list)
    for g in data["games"]:
        matchup = g["matchup"]
        if mode == "depth":
            val = g.get("minimax_depth")
        else:
            val = max(g.get("time_limit_p1") or 0, g.get("time_limit_p2") or 0)
        groups[(matchup, val)].append(g)
    return groups


def print_analysis(results, filename, mode, num_tests):
    alpha = 0.05
    bonf = alpha / num_tests if num_tests > 0 else alpha
    config_label = "Budget" if mode == "budget" else "Depth"

    print()
    print("=" * 90)
    print(f"  STATISTICAL ANALYSIS - {filename}")
    print(f"  Grouped by: {config_label}  |  "
          f"Comparisons: {num_tests}  |  Bonferroni alpha = {bonf:.4f}")
    print("=" * 90)

    for key, r in results:
        _, config_val = key
        fa, op = fmt(r["focus"]), fmt(r["opponent"])

        if mode == "budget":
            cfg = f"{config_val}s" if config_val else "No limit"
        else:
            cfg = f"depth {config_val}" if config_val is not None else "default"

        print()
        print(f"  -- {fa} vs {op}  [{config_label}: {cfg}]")
        print(f"     n = {r['n']} games")
        print(f"     Record:     {fa} {r['f_wins']}W / "
              f"{r['draws']}D / {r['o_wins']}L")
        print(f"     Win Rate:   {r['win_rate']:.1%}  "
              f"(95% CI: {r['ci'][0]:.1%} - {r['ci'][1]:.1%})")
        print(f"     Score Margin ({fa}):  "
              f"mean = {r['mean_margin']:+.1f},  "
              f"median = {r['median_margin']:+.1f},  "
              f"SD = {r['sd_margin']:.1f}")

        if r["w_p"] is not None:
            sig = "[YES]" if r["w_p"] < bonf else "[no]"
            print(f"     Wilcoxon Signed-Rank:  "
                  f"W = {r['w_stat']:.0f},  p = {r['w_p']:.6f}  {sig}")
        else:
            print(f"     Wilcoxon Signed-Rank:  N/A (insufficient variation)")

        if r["b_p"] is not None:
            sig = "[YES]" if r["b_p"] < bonf else "[no]"
            print(f"     Binomial Test:         "
                  f"p = {r['b_p']:.6f}  {sig}")
        else:
            print(f"     Binomial Test:         N/A")

        print(f"     Effect Size:           "
              f"r = {r['r']:+.3f}  ({r['r_label']})")
        print("  " + "-" * 80)

    print()
    print("-" * 90)
    print("  SUMMARY TABLE")
    print("-" * 90)
    print()

    hdr = (f"  {'Matchup':<26} {config_label:>7}  {'N':>3}  "
           f"{'Record':>9}  {'Win % [95% CI]':>21}  "
           f"{'Wilcox p':>9}  {'Binom p':>9}  "
           f"{'r':>7}  {'Size':>6}  {'Sig':>4}")
    print(hdr)
    print("  " + "-" * 86)

    for key, r in results:
        _, cv = key
        fa, op = fmt(r["focus"]), fmt(r["opponent"])
        matchup = f"{fa} v {op}"

        if mode == "budget":
            cfg = f"{cv}s" if cv else "-"
        else:
            cfg = f"d={cv}" if cv is not None else "-"

        rec = f"{r['f_wins']}/{r['draws']}/{r['o_wins']}"
        wr = f"{r['win_rate']:.0%} [{r['ci'][0]:.0%}-{r['ci'][1]:.0%}]"
        wp = f"{r['w_p']:.4f}" if r["w_p"] is not None else "  -"
        bp = f"{r['b_p']:.4f}" if r["b_p"] is not None else "  -"

        sig = []
        if r["w_p"] is not None and r["w_p"] < bonf:
            sig.append("W")
        if r["b_p"] is not None and r["b_p"] < bonf:
            sig.append("B")
        sig_s = ",".join(sig) or "-"

        print(f"  {matchup:<26} {cfg:>7}  {r['n']:>3}  {rec:>9}  "
              f"{wr:>21}  {wp:>9}  {bp:>9}  "
              f"{r['r']:>+6.3f}  {r['r_label']:>6}  {sig_s:>4}")

    print()
    print(f"  Sig: W = Wilcoxon, B = Binomial "
          f"(Bonferroni alpha = {bonf:.4f})")
    print()


def save_latex(results, filename, mode, num_tests):
    alpha = 0.05
    bonf = alpha / num_tests if num_tests > 0 else alpha
    config_col = "Budget" if mode == "budget" else "Depth"

    safe_fname = filename.replace("_", r"\_")
    label = filename.replace(".json", "")

    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        r"\caption{Statistical significance results - " + safe_fname + "}",
        r"\label{tab:stats-" + label + "}",
        r"\small",
        r"\begin{tabular}{l r r l r r r r l}",
        r"\toprule",
        (f"Matchup & {config_col} & $n$ & Record & "
         r"Win\% [95\% CI] & Wilcoxon $p$ & Binomial $p$ & $r$ & Sig. \\"),
        r"\midrule",
    ]

    for key, r in results:
        _, cv = key
        fa, op = fmt(r["focus"]), fmt(r["opponent"])
        matchup = f"{fa} v {op}"

        if mode == "budget":
            cfg = f"{cv}s" if cv else "---"
        else:
            cfg = str(cv) if cv is not None else "---"

        rec = f"{r['f_wins']}/{r['draws']}/{r['o_wins']}"
        wr = (f"{r['win_rate']:.0%} "
              f"[{r['ci'][0]:.0%}--{r['ci'][1]:.0%}]")
        wp = f"{r['w_p']:.4f}" if r["w_p"] is not None else "---"
        bp = f"{r['b_p']:.4f}" if r["b_p"] is not None else "---"
        ef = f"{r['r']:+.3f}"

        sig = []
        if r["w_p"] is not None and r["w_p"] < bonf:
            sig.append("W")
        if r["b_p"] is not None and r["b_p"] < bonf:
            sig.append("B")
        sig_s = ",".join(sig) or "---"

        lines.append(
            f"{matchup} & {cfg} & {r['n']} & {rec} & "
            f"{wr} & {wp} & {bp} & {ef} & {sig_s} \\\\"
        )

    lines += [
        r"\bottomrule",
        r"\end{tabular}",
        r"\par\vspace{4pt}",
        (rf"\footnotesize{{Bonferroni-adjusted $\alpha = {bonf:.4f}$ "
         rf"({num_tests} comparisons). "
         r"Sig: W~=~Wilcoxon signed-rank, B~=~binomial test. "
         r"$r$~=~rank-biserial correlation (effect size).}}"),
        r"\end{table}",
    ]

    os.makedirs(RESULTS_DIR, exist_ok=True)
    tex_path = os.path.join(RESULTS_DIR, label + "_stats.tex")
    with open(tex_path, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"  LaTeX table saved -> {tex_path}")


def print_methodology(file_comparisons):
    # Print the per-file Bonferroni numbers so they can be referenced
    # alongside the table output.
    print()
    print("=" * 90)
    print("  Bonferroni adjustments per file")
    print("=" * 90)
    for fname, k in file_comparisons:
        bonf = 0.05 / k if k > 0 else 0.05
        print(f"    - {fname}: {k} comparisons "
              f"(adjusted alpha = 0.05/{k} = {bonf:.4f})")
    print()


def run_file(filepath, save_tex=True):
    with open(filepath) as f:
        data = json.load(f)

    filename = os.path.basename(filepath)
    mode = detect_grouping(data)
    groups = group_games(data, mode)

    results = []
    for key in sorted(groups, key=lambda k: (k[0], k[1] or 0)):
        games = groups[key]
        ca, cb = key[0].split(" vs ")
        focus, opponent, _ = focus_order(ca.strip(), cb.strip())
        res = analyse_group(games, focus, opponent)
        results.append((key, res))

    num_tests = len(results)
    print_analysis(results, filename, mode, num_tests)

    if save_tex:
        save_latex(results, filename, mode, num_tests)

    return results


def main():
    parser = argparse.ArgumentParser(
        description="Statistical significance tests for Othello AI game data")
    parser.add_argument(
        "-f", "--file", nargs="*",
        help="Data file(s) in data/ to analyse (omit .json extension)")
    parser.add_argument(
        "--no-latex", action="store_true",
        help="Skip generating LaTeX table files")
    args = parser.parse_args()

    if args.file:
        files = []
        for f in args.file:
            fname = f if f.endswith(".json") else f + ".json"
            path = os.path.join(DATA_DIR, fname)
            if os.path.exists(path):
                files.append(path)
            else:
                print(f"WARNING: {path} not found")
    else:
        files = sorted(
            os.path.join(DATA_DIR, f) for f in os.listdir(DATA_DIR)
            if f.endswith(".json") and not f.startswith("human_")
        )

    if not files:
        print("No data files found in", DATA_DIR)
        sys.exit(1)

    file_comparisons = []
    for fp in files:
        results = run_file(fp, save_tex=not args.no_latex)
        file_comparisons.append((os.path.basename(fp), len(results)))

    print_methodology(file_comparisons)


if __name__ == "__main__":
    main()
