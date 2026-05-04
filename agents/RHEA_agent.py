from agents.agent import Agent
from store import register_agent
import numpy as np
import time
from helpers import execute_move, check_endgame, get_valid_moves

# Phase-dependent weights for the six features. RHEA leans much harder on
# mobility than the GA does, especially in the opening.
_RHEA_EARLY = np.array([1.0, 15.0, 5.0, 2.0, 0.5, 3.0])
_RHEA_MID   = np.array([1.2, 10.0, 5.0, 3.0, 1.0, 2.0])
_RHEA_LATE  = np.array([0.8,  5.0, 5.0, 4.0, 3.0, 1.0])


class ActionSequence:
    """
    A single plan in the RHEA population.

    Stored as a fixed-length array of integers. At evaluation time, action
    index i is mapped to a real move with:

        sorted_moves = sort_by_heuristic(board, valid_moves)
        chosen_move  = sorted_moves[action_index % len(sorted_moves)]

    Working with small integers keeps the crossover/mutation operators
    simple while letting the actual move depend on the board state.
    """

    def __init__(self, horizon_length, actions=None):
        self.horizon_length = horizon_length
        if actions is None:
            # Big range; we'll take modulo with the number of valid moves
            # when the sequence is decoded.
            self.actions = np.random.randint(0, 100, horizon_length)
        else:
            self.actions = np.array(actions)
        self.fitness = float('-inf')

    def clone(self):
        s = ActionSequence(self.horizon_length, self.actions.copy())
        s.fitness = self.fitness
        return s


@register_agent("rhea_agent")
class RHEAAgent(Agent):
    """
    Rolling Horizon Evolutionary Algorithm agent for Othello.

    Compared with the GeneticAgent, this one evolves the actual move
    sequence rather than the weights of an evaluation function. Each turn
    it:

      1. Seeds a population from the best plan of the previous turn.
      2. Scores each plan by simulating the game forward.
      3. Evolves the population with selection, crossover and mutation.
      4. Plays only the first move of the best plan.
      5. Shifts the rest of the plan along and reuses it next turn.
    """

    def __init__(self):
        super(RHEAAgent, self).__init__()
        self.name = "RHEAAgent"
        self.autoplay = True

        # RHEA hyper-parameters. Defaults are picked for a 2 s/move budget.
        self.population_size = 20
        self.horizon_length  = 5          # plies of look-ahead
        self.generations     = 40
        self.mutation_rate   = 0.25
        self.crossover_rate  = 0.80
        self.tournament_size = 3
        self.elitism_count   = 2
        self.time_limit      = 1.90       # hard budget (seconds)

        # Holds the best plan from the previous turn so we can shift and
        # reuse it.
        self.previous_best = None

    # Called once per turn by the simulator. chess_board is an
    # (N, N) numpy array; player/opponent are 1 or 2.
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
            self.previous_best = None
            return valid_moves[0]

        best_seq = self._run_rhea(chess_board, player, opponent, start_time)
        best_move = self._decode_first_action(best_seq, chess_board,
                                              player, opponent)

        self.last_turn_convergence = self._turn_convergence
        self.last_turn_eval_count = self._eval_count

        elapsed = time.time() - start_time
        print(f"RHEA Agent's turn took {elapsed:.4f}s")
        return best_move

    def _run_rhea(self, chess_board, player, opponent, start_time):
        population = self._initialize_population(chess_board, player, opponent)
        gen = 0
        best_ind = None

        while gen < self.generations and (time.time() - start_time) < self.time_limit * 0.85:
            # Evaluate the current population.
            for ind in population:
                if (time.time() - start_time) >= self.time_limit * 0.80:
                    break
                ind.fitness = self._evaluate_sequence(ind, chess_board,
                                                      player, opponent)

            population.sort(key=lambda x: x.fitness, reverse=True)

            if best_ind is None or population[0].fitness > best_ind.fitness:
                best_ind = population[0].clone()

            fitnesses = [ind.fitness for ind in population]
            self._turn_convergence.append({
                "gen": gen,
                "best_fitness": round(population[0].fitness, 4),
                "mean_fitness": round(float(np.mean(fitnesses)), 4),
                "elapsed_ms": round((time.time() - start_time) * 1000, 2),
            })

            if (time.time() - start_time) >= self.time_limit * 0.85:
                break

            # Build the next generation.
            new_pop = [population[i].clone()
                       for i in range(min(self.elitism_count, len(population)))]

            while len(new_pop) < self.population_size:
                p1 = self._tournament_selection(population)
                p2 = self._tournament_selection(population)
                if np.random.random() < self.crossover_rate:
                    c1, c2 = self._crossover(p1, p2)
                else:
                    c1, c2 = p1.clone(), p2.clone()
                self._mutate(c1)
                self._mutate(c2)
                new_pop.append(c1)
                if len(new_pop) < self.population_size:
                    new_pop.append(c2)

            population = new_pop
            gen += 1

        self.previous_best = best_ind
        print(f"RHEA completed {gen} generations")
        return best_ind if best_ind else population[0]

    def _initialize_population(self, chess_board, player, opponent):
        pop = []

        # Drop in the shifted previous plan if we have one.
        if self.previous_best is not None:
            pop.append(self._shift_sequence(self.previous_best))

        valid_moves = get_valid_moves(chess_board, player)
        if valid_moves:
            # All zeros decodes to "always pick the heuristically best move".
            greedy = ActionSequence(self.horizon_length)
            greedy.actions = np.zeros(self.horizon_length, dtype=int)
            pop.append(greedy)
            # A second seed that's biased towards the top moves but with
            # some variation.
            biased = ActionSequence(self.horizon_length)
            biased.actions = np.random.randint(
                0, max(3, len(valid_moves) // 2), self.horizon_length)
            pop.append(biased)

        while len(pop) < self.population_size:
            pop.append(ActionSequence(self.horizon_length))
        return pop

    def _shift_sequence(self, seq):
        # Shift the plan left by one and stick a random index on the end.
        a = np.zeros(self.horizon_length, dtype=int)
        a[:-1] = seq.actions[1:]
        a[-1] = np.random.randint(0, 100)
        return ActionSequence(self.horizon_length, a)

    def _evaluate_sequence(self, seq, chess_board, player, opponent):
        # Play the sequence forward (us = seq, opponent = greedy) and
        # return the fitness of the resulting board from our perspective.
        self._eval_count += 1
        board = np.copy(chess_board)
        cur, opp = player, opponent
        seq_idx = 0                           # pointer into the action sequence

        for _ in range(self.horizon_length):
            is_end, s1, s2 = check_endgame(board, cur, opp)
            if is_end:
                diff = self._score_diff(s1, s2, player)
                return 1000.0 + diff if diff > 0 else -1000.0 + diff

            moves = get_valid_moves(board, cur)
            if not moves:
                cur, opp = opp, cur
                continue

            if cur == player:
                sorted_m = self._sort_moves(board, moves, cur, opp)
                idx = seq.actions[seq_idx] % len(sorted_m)
                move = sorted_m[idx]
                seq_idx += 1
            else:
                # Opponent plays greedily
                sorted_m = self._sort_moves(board, moves, cur, opp)
                move = sorted_m[0]

            execute_move(board, move, cur)
            cur, opp = opp, cur

            if seq_idx >= self.horizon_length:
                break

        return self._evaluate_board(board, player, opponent)

    def _sort_moves(self, board, moves, player, opponent):
        # Order the legal moves by their heuristic value, best first.
        scored = []
        for m in moves:
            tb = np.copy(board)
            execute_move(tb, m, player)
            scored.append((m, self._evaluate_board(tb, player, opponent)))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [m for m, _ in scored]

    def _evaluate_board(self, board, player, opponent):
        # Pick the right phase weights and dot them with the feature vector.
        stage = self._game_phase(board)
        features = self._compute_features(board, player, opponent)

        if stage < 0.33:
            return float(np.dot(_RHEA_EARLY, features))
        elif stage < 0.66:
            return float(np.dot(_RHEA_MID, features))
        else:
            return float(np.dot(_RHEA_LATE, features))

    def _tournament_selection(self, population):
        idxs = np.random.choice(len(population),
                                min(self.tournament_size, len(population)),
                                replace=False)
        best = max(idxs, key=lambda i: population[i].fitness)
        return population[best].clone()

    def _crossover(self, p1, p2):
        # Single-point crossover on the action arrays.
        pt = np.random.randint(1, self.horizon_length)
        c1a = np.concatenate([p1.actions[:pt], p2.actions[pt:]])
        c2a = np.concatenate([p2.actions[:pt], p1.actions[pt:]])
        return (ActionSequence(self.horizon_length, c1a),
                ActionSequence(self.horizon_length, c2a))

    def _mutate(self, ind):
        for i in range(len(ind.actions)):
            if np.random.random() < self.mutation_rate:
                ind.actions[i] = np.random.randint(0, 100)

    def _decode_first_action(self, seq, chess_board, player, opponent):
        moves = get_valid_moves(chess_board, player)
        if not moves:
            return None
        sorted_m = self._sort_moves(chess_board, moves, player, opponent)
        return sorted_m[seq.actions[0] % len(sorted_m)]
