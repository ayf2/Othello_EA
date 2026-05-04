from agents.agent import Agent
from store import register_agent
import numpy as np
import time
from helpers import execute_move, check_endgame, get_valid_moves, DIRECTIONS


@register_agent("minimax_agent")
class MinimaxAgent(Agent):
    def __init__(self):
        super(MinimaxAgent, self).__init__()
        self.name = "MinimaxAgent"
        self.time_limit = 1.90
        self.depth = 3

    def step(self, chess_board, player, opponent):
        start_time = time.time()
        best_move = None
        _, move = self.minimax(chess_board, player, opponent, self.depth, True)
        if move is not None:
            best_move = move
        time_taken = time.time() - start_time
        print("My minimax AI's turn took ", time_taken, "seconds.")
        return best_move

    def minimax(self, chess_board, player, opponent, depth, isMax,
                alpha=float('-inf'), beta=float('inf')):
        best_move = None
        is_endgame, player_score, opponent_score = check_endgame(chess_board, player, opponent)
        if depth == 0 or is_endgame:
            return self.eval(chess_board, player, opponent), best_move
        if isMax:
            value = float('-inf')
            best_move = None
            legal_player_moves = get_valid_moves(chess_board, player)
            for move in legal_player_moves:
                new_board = np.copy(chess_board)
                execute_move(new_board, move, player)
                move_value = self.minimax(new_board, player, opponent,
                                          depth - 1, False, alpha, beta)
                if move_value[0] > value:
                    value = move_value[0]
                    best_move = move
                alpha = max(alpha, value)
                if alpha >= beta:
                    break
            return value, best_move
        else:
            value = float('inf')
            best_move = None
            legal_opponent_moves = get_valid_moves(chess_board, opponent)
            for move in legal_opponent_moves:
                new_board = np.copy(chess_board)
                execute_move(new_board, move, opponent)
                move_value = self.minimax(new_board, player, opponent,
                                          depth - 1, True, alpha, beta)
                if move_value[0] < value:
                    value = move_value[0]
                    best_move = move
                beta = min(beta, value)
                if alpha >= beta:
                    break
            return value, best_move

    def eval(self, chess_board, player, opponent):
        corners = [(0, 0), (0, len(chess_board)-1), (len(chess_board)-1, 0), (len(chess_board)-1, len(chess_board)-1)]
        cornerVal = 100
        total_squares = len(chess_board)*len(chess_board)
        total_pieces = np.sum(chess_board != 0)
        stage = total_pieces / total_squares
        corner_score = 0
        stability_score = 0
        mobility_score = 0
        piece_score = 0

        for corner in corners:
            if chess_board[corner[0]][corner[1]] == player:
                corner_score += cornerVal
            elif chess_board[corner[0]][corner[1]] == opponent:
                corner_score -= cornerVal

        for row in range(len(chess_board)):
            for col in range(len(chess_board[row])):
                if chess_board[row][col] == player and self.is_stable(chess_board, row, col, player):
                    stability_score += 10
                elif chess_board[row][col] == opponent and self.is_stable(chess_board, row, col, opponent):
                    stability_score -= 10

        player_moves = len(get_valid_moves(chess_board, player))
        opponent_moves = len(get_valid_moves(chess_board, opponent))
        mobility_score = 10 * (player_moves - opponent_moves)

        player_pieces = np.sum(chess_board == player)
        opponent_pieces = np.sum(chess_board == opponent)
        piece_score = player_pieces - opponent_pieces

        if stage < 0.3:
            return 0.5 * mobility_score + 1.5 * corner_score + 0.5 * stability_score
        elif stage < 0.7:
            return 1.0 * mobility_score + 1.5 * corner_score + 0.8 * stability_score + 0.2 * piece_score
        else:
            return 0.2 * mobility_score + 2.0 * corner_score + 1.0 * piece_score + 0.5 * stability_score

    def is_stable(self, chess_board, row, col, player):
        if (row == 0 or row == len(chess_board) - 1) or (col == 0 or col == len(chess_board[0]) - 1):
            return True
        for dr, dc in DIRECTIONS:
            r, c = row + dr, col + dc
            if 0 <= r < len(chess_board) and 0 <= c < len(chess_board[0]) and chess_board[r][c] != player:
                return False
        return True
