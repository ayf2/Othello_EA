from agents.agent import Agent
from store import register_agent
import numpy as np
import time
from helpers import (
    count_capture, execute_move, check_endgame,
    get_valid_moves,
)

# Per-phase multipliers for the six features (positional, mobility, corner,
# stability, piece, frontier). Tuned by hand against random/minimax openings.
_PHASE_EARLY = np.array([1.2, 1.3, 1.0, 0.8, 0.3, 1.1])
_PHASE_MID   = np.array([1.0, 1.0, 1.3, 1.2, 0.5, 0.9])
_PHASE_LATE  = np.array([0.6, 0.5, 1.1, 1.0, 1.5, 0.4])


class Chromosome:
    """
    A single individual in the GA population. Stores 6 real weights, one per
    board feature: positional, mobility, corner, stability, piece, frontier.
    """
    NUM_WEIGHTS = 6

    def __init__(self, weights=None):
        if weights is None:
            self.weights = np.random.uniform(-1, 1, self.NUM_WEIGHTS)
        else:
            self.weights = np.array(weights, dtype=float)
        self.fitness = 0.0
        self.shared_fitness = 0.0

    def clone(self):
        c = Chromosome(self.weights.copy())
        c.fitness = self.fitness
        c.shared_fitness = self.shared_fitness
        return c


@register_agent("genetic_agent")
class GeneticAgent(Agent):
    """
    Othello agent that runs a small GA each turn to evolve the weights of
    its evaluation function, then uses iterative-deepening alpha-beta with
    those weights to pick a move.
    """

    def __init__(self):
        super(GeneticAgent, self).__init__()
        self.name = "GeneticAgent"
        self.autoplay = True

        # GA hyper-parameters
        self.population_size = 14
        self.generations     = 50
        self.elitism_count   = 2
        self.crossover_rate  = 0.80
        self.tournament_size = 3

        self.mutation_rate   = 0.25
        self.mutation_sigma  = 0.30

        self.time_limit      = 1.90
        self.ga_time_fraction = 0.65

        self.num_rollouts   = 1
        self.rollout_depth  = 6

        self.diversity_restart_threshold = 0.08

        self.population = self._initialize_population()
        self.best_chromosome = None

    @staticmethod
    def _corner_adjacents(bs):
        # Each corner mapped to the three squares right next to it
        # (the two C-squares plus the X-square).
        last = bs - 1
        return {
            (0, 0):       [(0, 1), (1, 0), (1, 1)],
            (0, last):    [(0, last - 1), (1, last), (1, last - 1)],
            (last, 0):    [(last, 1), (last - 1, 0), (last - 1, 1)],
            (last, last): [(last, last - 1), (last - 1, last), (last - 1, last - 1)],
        }

    def _initialize_population(self):
        seeds = [
            [1.0, 0.8, 1.0, 0.6, 0.1, 0.5],
            [0.8, 1.0, 0.8, 0.5, 0.2, 0.4],
            [1.0, 0.5, 1.2, 0.8, 0.1, 0.3],
            [0.7, 0.7, 0.9, 1.0, 0.3, 0.6],
            [0.9, 0.9, 1.0, 0.7, 0.2, 0.5],
        ]
        pop = [Chromosome(w) for w in seeds]
        while len(pop) < self.population_size:
            w = np.random.uniform(-0.5, 1.5, Chromosome.NUM_WEIGHTS)
            pop.append(Chromosome(w))
        return pop

    def step(self, chess_board, player, opponent):
        self._turn_convergence = []
        self._eval_count = 0
        self.last_turn_convergence = []
        self.last_turn_eval_count = 0

        start_time = time.time()
        valid_moves = get_valid_moves(chess_board, player)

        if not valid_moves:
            return None
        if len(valid_moves) == 1:
            return valid_moves[0]

        if self.best_chromosome is not None:
            self.best_chromosome.fitness = self._evaluate_chromosome(
                self.best_chromosome, chess_board, player, opponent)

        best_weights = self._run_ga(chess_board, player, opponent, start_time)
        best_move = self._select_best_move(
            chess_board, player, opponent, best_weights, start_time)

        self.last_turn_convergence = self._turn_convergence
        self.last_turn_eval_count = self._eval_count

        elapsed = time.time() - start_time
        print(f"Genetic Agent's turn took {elapsed:.4f}s")
        return best_move

    def _run_ga(self, chess_board, player, opponent, start_time):
        ga_budget = self.time_limit * self.ga_time_fraction
        gen = 0

        while gen < self.generations and (time.time() - start_time) < ga_budget:
            self._evaluate_population(
                chess_board, player, opponent, start_time, ga_budget)

            self._apply_fitness_sharing()

            self.population.sort(key=lambda c: c.shared_fitness, reverse=True)

            if (self.best_chromosome is None
                    or self.population[0].fitness > self.best_chromosome.fitness):
                self.best_chromosome = self.population[0].clone()

            diversity = self._population_diversity()
            fitnesses = [c.fitness for c in self.population]
            self._turn_convergence.append({
                "gen": gen,
                "best_fitness": round(self.population[0].fitness, 4),
                "mean_fitness": round(float(np.mean(fitnesses)), 4),
                "diversity": round(diversity, 4),
                "elapsed_ms": round((time.time() - start_time) * 1000, 2),
            })

            if (time.time() - start_time) >= ga_budget:
                break

            if diversity < self.diversity_restart_threshold:
                self._partial_restart()

            adapt = 1.0 + 2.0 * max(0.0, 1.0 - diversity / 0.3)
            cur_sigma = min(self.mutation_sigma * adapt, 0.80)
            cur_rate = min(self.mutation_rate * adapt, 0.55)

            new_pop = [self.population[i].clone()
                       for i in range(min(self.elitism_count, len(self.population)))]

            while len(new_pop) < self.population_size:
                p1 = self._tournament_selection()
                p2 = self._tournament_selection()
                if np.random.random() < self.crossover_rate:
                    c1, c2 = (self._sbx_crossover(p1, p2)
                              if np.random.random() < 0.5
                              else self._blx_crossover(p1, p2))
                else:
                    c1, c2 = p1.clone(), p2.clone()
                self._mutate(c1, cur_rate, cur_sigma)
                self._mutate(c2, cur_rate, cur_sigma)
                new_pop.append(c1)
                if len(new_pop) < self.population_size:
                    new_pop.append(c2)

            self.population = new_pop
            gen += 1

        if self.best_chromosome is not None:
            return self.best_chromosome.weights
        self.population.sort(key=lambda c: c.fitness, reverse=True)
        return self.population[0].weights

    def _evaluate_population(self, chess_board, player, opponent,
                             start_time, budget):
        for chrom in self.population:
            if (time.time() - start_time) >= budget:
                break
            chrom.fitness = self._evaluate_chromosome(
                chrom, chess_board, player, opponent)

    def _evaluate_chromosome(self, chrom, chess_board, player, opponent):
        """
        Fitness for one chromosome. Score is built from:
          - a 2-ply minimax score (35% self / 65% opponent-reply),
          - a small penalty for moves next to an empty corner,
          - one short random rollout to add some strategic signal.
        Phase weighting is handled inside _weighted_eval.
        """
        self._eval_count += 1
        valid_moves = get_valid_moves(chess_board, player)
        if not valid_moves:
            return 0.0

        phase = self._game_phase(chess_board)
        bs = chess_board.shape[0]
        corner_adj = self._corner_adjacents(bs)

        best_move = None
        best_score = float('-inf')
        for move in valid_moves:
            board = np.copy(chess_board)
            execute_move(board, move, player)
            score = self._weighted_eval(
                board, player, opponent, chrom.weights, phase)
            score += self._corner_proximity_penalty(
                chess_board, move, corner_adj)
            if score > best_score:
                best_score = score
                best_move = move

        board_after = np.copy(chess_board)
        execute_move(board_after, best_move, player)
        opp_moves = get_valid_moves(board_after, opponent)

        if not opp_moves:
            return best_score + 50.0

        worst_reply = float('inf')
        for opp_move in opp_moves:
            board2 = np.copy(board_after)
            execute_move(board2, opp_move, opponent)
            s = self._weighted_eval(
                board2, player, opponent, chrom.weights, phase)
            worst_reply = min(worst_reply, s)

        minimax_score = 0.35 * best_score + 0.65 * worst_reply

        rollout_bonus = self._rollout_score(board_after, player, opponent)

        return 0.80 * minimax_score + 0.20 * rollout_bonus

    @staticmethod
    def _corner_proximity_penalty(board, move, corner_adj):
        # Discourage moves next to a corner that's still empty - those
        # squares often hand the corner to the opponent.
        penalty = 0.0
        for (cr, cc), adjs in corner_adj.items():
            if board[cr][cc] == 0:
                for ar, ac in adjs:
                    if move[0] == ar and move[1] == ac:
                        penalty -= 25.0
                        break
        return penalty

    def _rollout_score(self, board, player, opponent):
        # Cheap random playout to give the evaluation a longer-term hint.
        total = 0.0
        for _ in range(self.num_rollouts):
            b = np.copy(board)
            cur, opp = opponent, player
            for _ in range(self.rollout_depth):
                moves = get_valid_moves(b, cur)
                if not moves:
                    cur, opp = opp, cur
                    moves = get_valid_moves(b, cur)
                    if not moves:
                        break
                execute_move(b, moves[np.random.randint(len(moves))], cur)
                cur, opp = opp, cur
            p_cnt = float(np.sum(b == player))
            o_cnt = float(np.sum(b == opponent))
            total += 100.0 * (p_cnt - o_cnt) / (p_cnt + o_cnt + 1)
        return total / max(self.num_rollouts, 1)

    # Board evaluation: dot product of weights with the six features,
    # multiplied element-wise by the current phase vector.
    def _weighted_eval(self, board, player, opponent, weights, phase=None):
        if phase is None:
            phase = self._game_phase(board)

        features = self._compute_features(board, player, opponent)

        if phase < 0.33:
            phase_mod = _PHASE_EARLY
        elif phase < 0.66:
            phase_mod = _PHASE_MID
        else:
            phase_mod = _PHASE_LATE

        return float(np.dot(weights * phase_mod, features))

    # GA operators

    def _tournament_selection(self):
        idxs = np.random.choice(
            len(self.population),
            min(self.tournament_size, len(self.population)),
            replace=False)
        best = max(idxs, key=lambda i: self.population[i].shared_fitness)
        return self.population[best].clone()

    @staticmethod
    def _blx_crossover(p1, p2, alpha=0.5):
        # BLX-alpha crossover. Output is clipped back into [-2, 2].
        c1w = np.empty(Chromosome.NUM_WEIGHTS)
        c2w = np.empty(Chromosome.NUM_WEIGHTS)
        for i in range(Chromosome.NUM_WEIGHTS):
            lo = min(p1.weights[i], p2.weights[i])
            hi = max(p1.weights[i], p2.weights[i])
            span = hi - lo
            c1w[i] = np.random.uniform(lo - alpha * span, hi + alpha * span)
            c2w[i] = np.random.uniform(lo - alpha * span, hi + alpha * span)
        np.clip(c1w, -2.0, 2.0, out=c1w)
        np.clip(c2w, -2.0, 2.0, out=c2w)
        return Chromosome(c1w), Chromosome(c2w)

    @staticmethod
    def _sbx_crossover(p1, p2, eta=2.0):
        # Simulated Binary Crossover. Tends to put children closer to the
        # parents than BLX, which is useful for exploiting good regions.
        c1w = np.empty(Chromosome.NUM_WEIGHTS)
        c2w = np.empty(Chromosome.NUM_WEIGHTS)
        for i in range(Chromosome.NUM_WEIGHTS):
            u = np.random.random()
            if u <= 0.5:
                beta_q = (2.0 * u) ** (1.0 / (eta + 1.0))
            else:
                beta_q = (1.0 / (2.0 * (1.0 - u))) ** (1.0 / (eta + 1.0))
            c1w[i] = 0.5 * ((1 + beta_q) * p1.weights[i]
                             + (1 - beta_q) * p2.weights[i])
            c2w[i] = 0.5 * ((1 - beta_q) * p1.weights[i]
                             + (1 + beta_q) * p2.weights[i])
        np.clip(c1w, -2.0, 2.0, out=c1w)
        np.clip(c2w, -2.0, 2.0, out=c2w)
        return Chromosome(c1w), Chromosome(c2w)

    @staticmethod
    def _mutate(chrom, rate=0.25, sigma=0.30):
        # Gaussian mutation, applied gene-by-gene. The caller may bump
        # rate/sigma when diversity is low.
        for i in range(len(chrom.weights)):
            if np.random.random() < rate:
                chrom.weights[i] += np.random.normal(0, sigma)
                chrom.weights[i] = np.clip(chrom.weights[i], -2.0, 2.0)

    def _population_diversity(self):
        # Mean pairwise Euclidean distance, normalised to roughly [0, 1].
        n = len(self.population)
        if n < 2:
            return 0.0
        total = 0.0
        count = 0
        for i in range(n):
            for j in range(i + 1, n):
                total += np.linalg.norm(
                    self.population[i].weights - self.population[j].weights)
                count += 1
        # 9.8 is the max possible distance for weights bounded in [-2, 2]
        # (sqrt(6) * 4).
        return (total / count) / 9.8

    def _apply_fitness_sharing(self, sigma_share=0.5):
        # Standard fitness sharing: an individual's fitness is divided by the
        # number of similar individuals around it, so crowded regions get
        # discounted.
        n = len(self.population)
        for i in range(n):
            niche = 0.0
            for j in range(n):
                d = np.linalg.norm(
                    self.population[i].weights - self.population[j].weights)
                if d < sigma_share:
                    niche += 1.0 - d / sigma_share
            self.population[i].shared_fitness = (
                self.population[i].fitness / max(niche, 1.0))

    def _partial_restart(self):
        # Drop the worst half of the population and seed fresh random
        # individuals in their place.
        self.population.sort(key=lambda c: c.fitness, reverse=True)
        keep = len(self.population) // 2
        for i in range(keep, len(self.population)):
            self.population[i] = Chromosome()

    # Iterative-deepening alpha-beta used to pick the actual move,
    # given the weights returned by the GA loop above.
    def _select_best_move(self, chess_board, player, opponent,
                          weights, start_time):
        valid_moves = get_valid_moves(chess_board, player)
        if not valid_moves:
            return None

        phase = self._game_phase(chess_board)

        # Score every move at depth 1 so the deeper search has something
        # half-decent to work from.
        move_scores = []
        for move in valid_moves:
            board = np.copy(chess_board)
            execute_move(board, move, player)
            score = self._weighted_eval(
                board, player, opponent, weights, phase)
            move_scores.append((move, score))
        move_scores.sort(key=lambda x: x[1], reverse=True)
        ordered_moves = [m for m, _ in move_scores]

        best_move = ordered_moves[0]

        for depth in range(2, 10):
            remaining = self.time_limit - (time.time() - start_time)
            if remaining < self.time_limit * 0.08:
                break

            result, completed = self._alphabeta_root(
                chess_board, player, opponent, weights, depth,
                start_time, phase, ordered_moves)

            if result is not None:
                best_move = result
                # Move the best move from this depth to the front of the list
                # so the next iteration tries it first.
                if best_move in ordered_moves:
                    ordered_moves.remove(best_move)
                    ordered_moves.insert(0, best_move)

            if not completed:
                break

        return best_move

    def _alphabeta_root(self, chess_board, player, opponent,
                        weights, depth, start_time, phase, ordered_moves):
        if not ordered_moves:
            return None, True

        best_move = ordered_moves[0]
        alpha = float('-inf')
        beta = float('inf')

        for move in ordered_moves:
            if (time.time() - start_time) >= self.time_limit * 0.95:
                return best_move, False
            board = np.copy(chess_board)
            execute_move(board, move, player)
            score = self._alphabeta(
                board, opponent, player, weights,
                depth - 1, alpha, beta, False, player, start_time, phase)
            if score > alpha:
                alpha = score
                best_move = move

        return best_move, True

    def _alphabeta(self, board, cur_player, other_player, weights,
                   depth, alpha, beta, is_max, root_player, start_time,
                   phase):
        if (time.time() - start_time) >= self.time_limit * 0.95:
            return self._weighted_eval(
                board, root_player, 3 - root_player, weights, phase)

        is_end, s1, s2 = check_endgame(board, cur_player, other_player)
        if is_end:
            diff = self._score_diff(s1, s2, root_player)
            return 10000.0 * (1 if diff > 0 else (-1 if diff < 0 else 0)) + diff

        if depth == 0:
            return self._weighted_eval(
                board, root_player, 3 - root_player, weights, phase)

        moves = get_valid_moves(board, cur_player)
        if not moves:
            return self._alphabeta(
                board, other_player, cur_player, weights,
                depth, alpha, beta, not is_max,
                root_player, start_time, phase)

        # Sort moves by the position-weight matrix when there's still some
        # depth left. It's an O(1) lookup per move and gives alpha-beta
        # noticeably more cuts.
        if depth >= 2:
            pw = self._get_position_weights(board.shape[0])
            moves.sort(key=lambda m: pw[m[0]][m[1]], reverse=is_max)

        if is_max:
            value = float('-inf')
            for move in moves:
                b = np.copy(board)
                execute_move(b, move, cur_player)
                value = max(value, self._alphabeta(
                    b, other_player, cur_player, weights,
                    depth - 1, alpha, beta, False,
                    root_player, start_time, phase))
                alpha = max(alpha, value)
                if alpha >= beta:
                    break
            return value
        else:
            value = float('inf')
            for move in moves:
                b = np.copy(board)
                execute_move(b, move, cur_player)
                value = min(value, self._alphabeta(
                    b, other_player, cur_player, weights,
                    depth - 1, alpha, beta, True,
                    root_player, start_time, phase))
                beta = min(beta, value)
                if alpha >= beta:
                    break
            return value
