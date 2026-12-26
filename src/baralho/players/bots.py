"""Bots determinísticos (dada a semente) e o jogador humano no terminal."""
from __future__ import annotations

import random

from .base import Decision, Player, Turn


class RandomBot(Player):
    def __init__(self, seed: str = "0"):
        self.rng = random.Random(seed)

    def decide(self, turn: Turn) -> Decision:
        return Decision(self.rng.choice(turn.legal).id)


class HeuristicBot(Player):
    """Gasta a menor carta que vence, pede truco com mão forte e corre com mão fraca. Nunca blefa."""

    def __init__(self, seed: str = "0"):
        pass

    def decide(self, turn: Turn) -> Decision:
        game, obs = turn.game, turn.observation
        legal = {a.id for a in turn.legal}
        cards = sorted(obs["hand"], key=game.strength)
        if obs["team_hands"]:
            cards = sorted((c for h in obs["team_hands"].values() for c in h), key=game.strength)[-3:]
        strong = sum(game.strength(c) >= 8 for c in cards)  # 2, 3 ou manilha
        won_first = bool(obs["tricks"]) and obs["tricks"][0] == obs["team"]

        if "accept" in legal:
            good = strong >= 2 or (strong == 1 and (won_first or obs["deciding"] is None))
            if "raise" in legal and strong >= 2 and won_first:
                return Decision("raise")
            return Decision("accept" if good else "run")
        if "raise" in legal and (strong >= 2 or (strong and won_first)):
            return Decision("raise")

        table = [(s, game.strength(c) if c else -1) for s, c, _ in obs["table"]]
        best = max((p for _, p in table), default=None)
        if best is None:  # abrindo a vaza
            card = cards[0] if won_first else cards[-1]
        elif any(p == best and s % 2 == obs["team"] for s, p in table):  # parceiro já ganha
            card = cards[0]
        else:
            card = next((c for c in cards if game.strength(c) > best), cards[0])
        return Decision(f"play {card.code}")


class HumanPlayer(Player):
    def decide(self, turn: Turn) -> Decision:
        print(f"\n--- Assento {turn.seat} ---\n{turn.news}")
        for i, action in enumerate(turn.legal):
            print(f"  {i}: {action.text}")
        while True:
            choice = input("jogada> ").strip()
            if choice.isdigit() and int(choice) < len(turn.legal):
                break
        say = input("chat> ") if turn.chat else ""
        return Decision(turn.legal[int(choice)].id, say=say)


BOTS = {"random": RandomBot, "heuristic": HeuristicBot}
