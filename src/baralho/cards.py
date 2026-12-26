"""Cartas, comuns a todos os jogos de baralho."""
from __future__ import annotations

import random
from dataclasses import dataclass

SUITS = "OECP"  # ouros, espadas, copas, paus
SYMBOLS = dict(zip(SUITS, "♦♠♥♣"))


@dataclass(frozen=True)
class Card:
    rank: str
    suit: str

    @property
    def code(self) -> str:
        return self.rank + self.suit

    def __str__(self) -> str:
        return self.rank + SYMBOLS[self.suit]


def shuffled(ranks: str, seed: str) -> list[Card]:
    deck = [Card(r, s) for r in ranks for s in SUITS]
    random.Random(seed).shuffle(deck)
    return deck
