"""
Tests for the statistical-analysis primitives in statistics/stat_tests.py.

These check the small numerical helpers (Wilson interval, rank-biserial
effect size, effect-size labelling) on inputs whose answers are easy to
work out by hand. The aim isn't to re-test SciPy; it's to make sure the
code that wraps it isn't quietly returning the wrong thing.
"""

import os
import sys

import pytest

# stat_tests.py lives in the statistics/ subfolder, which isn't a package
# - add it to sys.path so the import is straightforward.
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
sys.path.insert(0, os.path.join(ROOT, "statistics"))

import stat_tests as st  # noqa: E402


def test_wilson_ci_zero_n_returns_zero_zero():
    lo, hi = st.wilson_ci(0, 0)
    assert lo == 0.0 and hi == 0.0


def test_wilson_ci_brackets_observed_proportion():
    # 30 wins out of 50 -> point estimate 0.6; CI must include it.
    lo, hi = st.wilson_ci(30, 50)
    assert 0.0 <= lo <= 0.6 <= hi <= 1.0


def test_wilson_ci_widens_for_smaller_samples():
    # Same observed proportion but fewer trials -> wider interval.
    lo_small, hi_small = st.wilson_ci(3, 5)
    lo_big, hi_big = st.wilson_ci(60, 100)
    assert (hi_small - lo_small) > (hi_big - lo_big)


def test_wilson_ci_clamped_to_unit_interval():
    # 100% wins on a small sample - upper bound stays <= 1.0.
    lo, hi = st.wilson_ci(10, 10)
    assert 0.0 <= lo <= 1.0
    assert 0.0 <= hi <= 1.0


def test_rank_biserial_zero_for_balanced_margins():
    # Equal positive and negative margins of the same magnitude cancel.
    assert st.rank_biserial([+1, -1, +2, -2]) == pytest.approx(0.0)


def test_rank_biserial_plus_one_when_all_margins_positive():
    assert st.rank_biserial([1, 2, 3, 4]) == pytest.approx(1.0)


def test_rank_biserial_minus_one_when_all_margins_negative():
    assert st.rank_biserial([-1, -2, -3, -4]) == pytest.approx(-1.0)


def test_rank_biserial_handles_only_zeros():
    # When every margin is zero the helper should return 0, not divide by zero.
    assert st.rank_biserial([0, 0, 0]) == 0.0


def test_effect_label_thresholds():
    assert st.effect_label(0.05) == "negligible"
    assert st.effect_label(0.20) == "small"
    assert st.effect_label(0.40) == "medium"
    assert st.effect_label(0.80) == "large"
    # Sign should not affect the label.
    assert st.effect_label(-0.40) == "medium"


def test_analyse_group_on_synthetic_clean_sweep():
    # Hand-built dataset: focus_agent wins all 5 games by 10 discs each.
    games = [
        {
            "player_1_agent": "focus",
            "player_2_agent": "opp",
            "player_1_score": 40,
            "player_2_score": 30,
            "winner": "focus",
        }
        for _ in range(5)
    ]
    res = st.analyse_group(games, focus_agent="focus", opponent="opp")
    assert res["n"] == 5
    assert res["f_wins"] == 5
    assert res["o_wins"] == 0
    assert res["draws"] == 0
    assert res["win_rate"] == 1.0
    assert res["mean_margin"] == pytest.approx(10.0)
    assert res["r"] == pytest.approx(1.0)
    assert res["r_label"] == "large"


def test_focus_order_prefers_genetic_over_minimax():
    # Per AGENT_PRIORITY, GA should be the focus when matched against minimax.
    focus, opp, _ = st.focus_order("genetic_agent", "minimax_agent")
    assert focus == "genetic_agent"
    assert opp == "minimax_agent"


def test_focus_order_swaps_when_input_order_is_reversed():
    focus, opp, swapped = st.focus_order("minimax_agent", "genetic_agent")
    assert focus == "genetic_agent"
    assert opp == "minimax_agent"
    assert swapped is True
