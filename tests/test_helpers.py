"""
Tests for the game-logic functions in helpers.py.

These cover the invariants the agents rely on: the standard opening
position, legal-move generation, the disc-flipping done by execute_move,
and the endgame check. They were written alongside the agents so any
later change to helpers.py that breaks these basics is caught straight
away rather than turning into a confusing agent bug later on.
"""

import numpy as np
import pytest

from constants import BOARD_SIZE
from helpers import (
    init_board,
    get_valid_moves,
    count_capture,
    execute_move,
    check_endgame,
)


def test_initial_board_has_four_centre_discs():
    board = init_board()
    assert board.shape == (BOARD_SIZE, BOARD_SIZE)
    assert int(np.count_nonzero(board == 1)) == 2
    assert int(np.count_nonzero(board == 2)) == 2
    # The other 60 squares are empty.
    assert int(np.count_nonzero(board == 0)) == BOARD_SIZE * BOARD_SIZE - 4


def test_initial_board_centre_pattern():
    # Standard Othello opening: white on the diagonal, black on the
    # anti-diagonal of the 2x2 centre block.
    board = init_board()
    mid = BOARD_SIZE // 2
    assert board[mid - 1][mid - 1] == 2
    assert board[mid][mid] == 2
    assert board[mid - 1][mid] == 1
    assert board[mid][mid - 1] == 1


def test_black_has_four_legal_opening_moves():
    board = init_board()
    moves = get_valid_moves(board, 1)
    assert len(moves) == 4
    # The four legal opening moves for Black are well-known.
    assert set(moves) == {(2, 3), (3, 2), (4, 5), (5, 4)}


def test_count_capture_zero_for_empty_target_square():
    # Playing on a square that doesn't bracket anything captures nothing.
    board = init_board()
    assert count_capture(board, (0, 0), 1) == 0


def test_count_capture_nonzero_for_legal_opening_move():
    board = init_board()
    # (2, 3) flips the white disc at (3, 3) for Black -> exactly 1 capture.
    assert count_capture(board, (2, 3), 1) == 1


def test_execute_move_flips_bracketed_disc():
    board = init_board()
    execute_move(board, (2, 3), 1)
    # The newly placed disc is Black.
    assert board[2][3] == 1
    # The previously-white square at (3, 3) is now Black.
    assert board[3][3] == 1
    # Total black count went from 2 -> 4 (placed one, flipped one).
    assert int(np.count_nonzero(board == 1)) == 4


def test_check_endgame_not_ended_at_start():
    board = init_board()
    ended, s1, s2 = check_endgame(board, 1, 2)
    assert ended is False
    assert int(s1) == 2
    assert int(s2) == 2


def test_check_endgame_full_board_is_terminal():
    # If the board is full, neither player has a move and the game is over.
    board = np.ones((BOARD_SIZE, BOARD_SIZE), dtype=int)
    board[0][0] = 2
    ended, s1, s2 = check_endgame(board, 1, 2)
    assert ended is True
    assert int(s1) == BOARD_SIZE * BOARD_SIZE - 1
    assert int(s2) == 1


def test_check_endgame_when_neither_side_can_move():
    # Both colours present but neither has anywhere to play -> game over.
    # An all-Black board with no empty squares is the simplest such case.
    board = np.ones((BOARD_SIZE, BOARD_SIZE), dtype=int)
    ended, s1, s2 = check_endgame(board, 1, 2)
    assert ended is True
    assert int(s1) == BOARD_SIZE * BOARD_SIZE
    assert int(s2) == 0


@pytest.mark.parametrize("player", [1, 2])
def test_both_players_have_four_legal_opening_moves(player):
    # By symmetry of the standard opening, each colour has exactly four
    # legal first moves; only Black actually gets to play one.
    board = init_board()
    assert len(get_valid_moves(board, player)) == 4
