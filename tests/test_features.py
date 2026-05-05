"""
Tests for the shared feature pipeline in agents/agent.py.

Both the GA and RHEA agents call _compute_features on every board they
look at, so anything broken here would silently corrupt every fitness
score and every forward simulation. The boards below are hand-built so
the expected values can be worked out on paper.

Feature order returned by _compute_features:
    [positional, mobility, corner, stability, piece, frontier]
"""

import numpy as np
import pytest

from constants import BOARD_SIZE
from agents.agent import Agent


@pytest.fixture
def agent():
    # The base Agent class has no step() of its own but the feature
    # methods only need the position-weight matrix that the constructor
    # already sets up.
    return Agent()


def _empty_board():
    return np.zeros((BOARD_SIZE, BOARD_SIZE), dtype=int)


def test_features_are_six_floats(agent):
    from helpers import init_board
    feats = agent._compute_features(init_board(), 1, 2)
    assert isinstance(feats, np.ndarray)
    assert feats.shape == (6,)
    assert feats.dtype.kind == "f"


def test_features_are_zero_on_symmetric_opening(agent):
    # The opening position is symmetric between Black and White, so every
    # difference-based feature should be 0 (or extremely close).
    from helpers import init_board
    feats = agent._compute_features(init_board(), 1, 2)
    assert feats[0] == pytest.approx(0.0)   # positional
    assert feats[2] == pytest.approx(0.0)   # corner control
    assert feats[4] == pytest.approx(0.0)   # piece count
    assert feats[5] == pytest.approx(0.0)   # frontier


def test_corner_feature_max_when_player_owns_all_four(agent):
    # All four corners owned by player 1, none by opponent -> corner = +100.
    board = _empty_board()
    for r, c in [(0, 0), (0, 7), (7, 0), (7, 7)]:
        board[r][c] = 1
    feats = agent._compute_features(board, 1, 2)
    assert feats[2] == pytest.approx(100.0)


def test_corner_feature_min_when_opponent_owns_all_four(agent):
    board = _empty_board()
    for r, c in [(0, 0), (0, 7), (7, 0), (7, 7)]:
        board[r][c] = 2
    feats = agent._compute_features(board, 1, 2)
    assert feats[2] == pytest.approx(-100.0)


def test_corner_feature_signs_cancel(agent):
    # Two corners each -> corner control should net out to zero.
    board = _empty_board()
    board[0][0] = 1
    board[7][7] = 1
    board[0][7] = 2
    board[7][0] = 2
    feats = agent._compute_features(board, 1, 2)
    assert feats[2] == pytest.approx(0.0)


def test_piece_feature_positive_when_player_has_more_discs(agent):
    # Five player discs, one opponent disc.
    board = _empty_board()
    board[3][3] = 1
    board[3][4] = 1
    board[4][3] = 1
    board[4][4] = 1
    board[2][2] = 1
    board[2][3] = 2
    feats = agent._compute_features(board, 1, 2)
    # Hand-calculated: 100 * (5 - 1) / (5 + 1 + 1) = 400 / 7
    assert feats[4] == pytest.approx(400.0 / 7.0)


def test_piece_feature_zero_when_counts_are_equal(agent):
    board = _empty_board()
    board[3][3] = 1
    board[4][4] = 1
    board[3][4] = 2
    board[4][3] = 2
    feats = agent._compute_features(board, 1, 2)
    assert feats[4] == pytest.approx(0.0)


def test_position_weights_match_classic_othello_table(agent):
    # The corner cells should be weighted +100 and the X-squares -50;
    # this is the well-known Othello positional table from Buro (1997).
    pw = agent._get_position_weights(BOARD_SIZE)
    for r, c in [(0, 0), (0, 7), (7, 0), (7, 7)]:
        assert pw[r][c] == 100
    for r, c in [(1, 1), (1, 6), (6, 1), (6, 6)]:
        assert pw[r][c] == -50


def test_game_phase_zero_on_empty_board(agent):
    assert agent._game_phase(_empty_board()) == pytest.approx(0.0)


def test_game_phase_one_on_full_board(agent):
    board = np.ones((BOARD_SIZE, BOARD_SIZE), dtype=int)
    assert agent._game_phase(board) == pytest.approx(1.0)


def test_game_phase_at_opening_is_small(agent):
    from helpers import init_board
    # Four discs out of 64 -> phase = 1/16.
    assert agent._game_phase(init_board()) == pytest.approx(4.0 / 64.0)


def test_score_diff_flips_sign_for_player_two(agent):
    # _score_diff is reported from the perspective of "us"; so a 30-20
    # board for player 1 is +10 if we are player 1 and -10 if we are 2.
    assert agent._score_diff(30, 20, player=1) == 10
    assert agent._score_diff(30, 20, player=2) == -10
