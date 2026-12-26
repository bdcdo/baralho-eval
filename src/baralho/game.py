"""Interface que todo jogo implementa. O motor não faz I/O e é determinístico dada a semente."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Event:
    """Algo que aconteceu. `to=None` é público; senão, só os assentos listados veem."""

    kind: str
    text: str
    data: dict[str, Any] = field(default_factory=dict)
    to: tuple[int, ...] | None = None

    def visible_to(self, seat: int) -> bool:
        return self.to is None or seat in self.to


@dataclass(frozen=True)
class Action:
    id: str
    text: str


class Game:
    """Contrato de um jogo.

    Subclasses definem `name`, `n_seats`, `team_of`, `start`, `current_seat`,
    `legal_actions`, `apply`, `observation`, `rules` e `is_over`, e mantêm
    `scores` (um valor por time).
    """

    name: str
    n_seats: int
    scores: list[int]

    def team_of(self, seat: int) -> int:
        raise NotImplementedError

    @property
    def has_partners(self) -> bool:
        """Só há chat quando algum time tem mais de um assento."""
        teams = [self.team_of(s) for s in range(self.n_seats)]
        return len(teams) != len(set(teams))

    def start(self) -> list[Event]:
        raise NotImplementedError

    def current_seat(self) -> int:
        raise NotImplementedError

    def legal_actions(self) -> list[Action]:
        raise NotImplementedError

    def apply(self, action_id: str) -> list[Event]:
        raise NotImplementedError

    def observation(self, seat: int) -> dict[str, Any]:
        raise NotImplementedError

    def rules(self) -> str:
        raise NotImplementedError

    @property
    def is_over(self) -> bool:
        raise NotImplementedError

    @property
    def winner(self) -> int | None:
        if not self.is_over:
            return None
        return max(range(len(self.scores)), key=self.scores.__getitem__)
