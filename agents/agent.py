import numpy as np
from helpers import DIRECTIONS, get_valid_moves

POSITION_WEIGHTS_8x8 = np.array([
    [ 100, -20,  10,   5,   5,  10, -20,  100],
    [ -20, -50,  -2,  -2,  -2,  -2, -50,  -20],
    [  10,  -2,   5,   1,   1,   5,  -2,   10],
    [   5,  -2,   1,   0,   0,   1,  -2,    5],
    [   5,  -2,   1,   0,   0,   1,  -2,    5],
    [  10,  -2,   5,   1,   1,   5,  -2,   10],
    [ -20, -50,  -2,  -2,  -2,  -2, -50,  -20],
    [ 100, -20,  10,   5,   5,  10, -20,  100],
], dtype=float)


class Agent:
    def __init__(self):
        """
        Initialize the agent, add a name which is used to register the agent
        """
        self.name = "DummyAgent"
        # Flag to indicate whether the agent can be used to autoplay
        self.autoplay = True

        self.position_weights = POSITION_WEIGHTS_8x8
        self._directions = DIRECTIONS

        # Convergence/eval bookkeeping; only the GA and RHEA subclasses fill these in
        self._turn_convergence = []
        self._eval_count = 0
        self.last_turn_convergence = []
        self.last_turn_eval_count = 0

    def __str__(self) -> str:
        return self.name

    def step(self, chess_board, player, opponent):
        """
        Main decision logic of the agent, which is called by the simulator.
        Extend this method to implement your own agent to play the game.

        Parameters
        ----------
        chess_board : numpy.ndarray of shape (board_size, board_size)
            The chess board with 0 representing an empty space, 1 for black (Player 1),
            and 2 for white (Player 2).
        player : int
            The current player (1 for black, 2 for white).
        opponent : int
            The opponent player (1 for black, 2 for white).

        Returns
        -------
        move_pos : tuple of int
            The position (x, y) where the player places the disc.
        """
        pass

    # Shared evaluation helpers used by GeneticAgent and RHEAAgent.

    def _compute_features(self, board, player, opponent):
        """
        Compute the six board features that the evolutionary agents share.
        Order is: positional, mobility, corner, stability, piece, frontier.
        """
        bs = board.shape[0]
        pw = self._get_position_weights(bs)

        p_mask = (board == player)
        o_mask = (board == opponent)

        positional = float(np.sum(pw * p_mask) - np.sum(pw * o_mask))

        pm = len(get_valid_moves(board, player))
        om = len(get_valid_moves(board, opponent))
        mobility = 100.0 * (pm - om) / (pm + om + 1)

        corners = [(0, 0), (0, bs - 1), (bs - 1, 0), (bs - 1, bs - 1)]
        corner = sum(25.0 if board[r][c] == player else
                     (-25.0 if board[r][c] == opponent else 0.0)
                     for r, c in corners)

        stability = self._stability_score(board, player, opponent, bs)

        pp = float(np.sum(p_mask))
        op = float(np.sum(o_mask))
        piece = 100.0 * (pp - op) / (pp + op + 1)

        frontier = self._frontier_score(board, player, opponent, bs)

        return np.array([positional, mobility, corner, stability, piece, frontier])

    @staticmethod
    def _game_phase(board):
        # Fraction of the board that is filled in. 0 means we are at the opening,
        # 1 means the endgame.
        return float(np.count_nonzero(board)) / (board.shape[0] ** 2)

    @staticmethod
    def _score_diff(p1_score, p2_score, player):
        # check_endgame returns (is_end, p1_pieces, p2_pieces); flip the sign
        # if our agent is player 2 so the bigger number is always good for us.
        return (p1_score - p2_score) if player == 1 else (p2_score - p1_score)

    def _get_position_weights(self, board_size):
        if board_size == 8:
            return self.position_weights
        w = np.zeros((board_size, board_size))
        last = board_size - 1
        for r, c in [(0, 0), (0, last), (last, 0), (last, last)]:
            w[r][c] = 100
        for r, c in [(1, 1), (1, last - 1), (last - 1, 1), (last - 1, last - 1)]:
            w[r][c] = -50
        for r, c in [(0, 1), (1, 0), (0, last - 1), (1, last),
                     (last - 1, 0), (last, 1), (last, last - 1), (last - 1, last)]:
            w[r][c] = -20
        for i in range(2, last - 1):
            for r, c in [(0, i), (last, i), (i, 0), (i, last)]:
                w[r][c] = 10
        return w

    def _stability_score(self, board, player, opponent, bs):
        score = 0.0
        corners = [(0, 0), (0, bs - 1), (bs - 1, 0), (bs - 1, bs - 1)]
        for r, c in corners:
            if board[r][c] == player:
                score += 10.0 + self._edge_run(board, r, c, player, bs)
            elif board[r][c] == opponent:
                score -= 10.0 + self._edge_run(board, r, c, opponent, bs)
        return score

    def _edge_run(self, board, cr, cc, player, bs):
        count = 0.0
        dr = 1 if cr == 0 else -1
        dc = 1 if cc == 0 else -1
        c = cc + dc
        while 0 <= c < bs and board[cr][c] == player:
            count += 2.0; c += dc
        r = cr + dr
        while 0 <= r < bs and board[r][cc] == player:
            count += 2.0; r += dr
        return count

    def _frontier_score(self, board, player, opponent, bs):
        dirs = self._directions
        pf = of = 0
        for r in range(bs):
            for c in range(bs):
                if board[r][c] == 0:
                    continue
                for dr, dc in dirs:
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < bs and 0 <= nc < bs and board[nr][nc] == 0:
                        if board[r][c] == player:
                            pf += 1
                        else:
                            of += 1
                        break
        return 100.0 * (of - pf) / (pf + of + 1)
