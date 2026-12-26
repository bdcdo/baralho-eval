"""O que todo assento recebe e devolve."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..game import Action


@dataclass
class Turn:
    seat: int
    observation: dict[str, Any]
    legal: list[Action]
    briefing: str  # regras e papel do assento (só a primeira vez interessa aos modelos)
    news: str  # o que o assento viu desde o último turno
    chat: bool
    game: Any  # acesso só para bots, e apenas a regras públicas (ex.: força de uma carta)
    correction: str = ""  # preenchido quando a resposta anterior foi inválida


@dataclass
class Decision:
    action: str
    say: str = ""
    note: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    tool_calls: list[str] = field(default_factory=list)  # qualquer item aqui contamina a partida


class PlayerError(RuntimeError):
    """O assento não consegue jogar (CLI falhou, sem cota, estourou o prazo)."""


class Player:
    spec = "?"

    def decide(self, turn: Turn) -> Decision:
        raise NotImplementedError

    def close(self) -> None:
        pass


def make_player(spec: str, seed: str, sandbox: Any = None) -> Player:
    """`bot:random`, `bot:heuristic`, `human`, `claude:modelo@effort`, `codex:...`, `agy:...`."""
    from . import bots, cli_agents

    kind, _, rest = spec.partition(":")
    if kind == "bot":
        if rest not in bots.BOTS:
            raise ValueError(f"bot desconhecido: {rest!r}; há {sorted(bots.BOTS)}")
        player = bots.BOTS[rest](seed)
    elif kind == "human":
        player = bots.HumanPlayer()
    elif kind in cli_agents.AGENTS:
        model, _, effort = rest.partition("@")
        player = cli_agents.AGENTS[kind](model or None, effort or None, sandbox)
    else:
        raise ValueError(f"jogador desconhecido: {spec!r}")
    player.spec = spec
    return player
