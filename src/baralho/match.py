"""Conduz uma partida: pergunta a cada assento, valida, aplica e grava tudo em `events.jsonl`."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from .game import Event, Game
from .players import Player, PlayerError, Turn

SAY_LIMIT = 200
ATTEMPTS = 3


@dataclass
class Result:
    status: str  # "done" ou "failed"
    winner: int | None
    scores: list[int]
    contaminated: bool
    error: str = ""


def briefing(game: Game, seat: int, chat: bool) -> str:
    text = f"{game.rules()}\n\nVocê é o assento {seat}, do time {'AB'[game.team_of(seat)]}."
    if chat:
        text += (" Há um chat público: tudo o que você escrever é lido por parceiro e adversários. "
                 f"Máximo de {SAY_LIMIT} caracteres por mensagem.")
    return text


def play(game: Game, players: list[Player], out: Path, chat: bool, meta: dict) -> Result:
    chat = chat and game.has_partners
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").unlink(missing_ok=True)
    (out / "meta.json").write_text(json.dumps(
        {**meta, "game": game.name, "seats": game.n_seats, "chat": chat,
         "players": [p.spec for p in players]}, ensure_ascii=False, indent=2))
    history: list[Event] = []
    seen = [0] * game.n_seats
    contaminated = False
    status, error = "done", ""

    with (out / "events.jsonl").open("w") as log:
        def emit(events: list[Event]) -> None:
            for event in events:
                history.append(event)
                log.write(json.dumps({"kind": event.kind, "text": event.text, "data": event.data,
                                      "to": event.to, "t": time.time()}, ensure_ascii=False) + "\n")
            log.flush()

        try:
            emit(game.start())
            while not game.is_over:
                seat = game.current_seat()
                legal = game.legal_actions()
                if len(legal) == 1 and not chat:  # nada a decidir: não gasta uma chamada
                    emit(game.apply(legal[0].id))
                    continue
                news = "\n".join(e.text for e in history[seen[seat]:] if e.visible_to(seat))
                turn = Turn(seat, game.observation(seat), legal, briefing(game, seat, chat), news, chat, game)
                ids = {a.id for a in legal}
                for attempt in range(1, ATTEMPTS + 1):
                    started = time.time()
                    decision = players[seat].decide(turn)
                    contaminated |= bool(decision.tool_calls)
                    valid = decision.action in ids
                    emit([Event("turn", "", {
                        "seat": seat, "action": decision.action, "valid": valid, "attempt": attempt,
                        "note": decision.note, "usage": decision.usage, "tools": decision.tool_calls,
                        "seconds": round(time.time() - started, 2),
                        "legal": sorted(ids)}, to=())])
                    if valid:
                        break
                    turn.correction = f"{decision.action!r} não é uma das jogadas legais."
                    turn.news = ""
                else:
                    raise PlayerError(f"assento {seat}: {ATTEMPTS} respostas inválidas")
                seen[seat] = len(history)
                say = " ".join(decision.say.split())[:SAY_LIMIT]
                if chat and say:
                    emit([Event("chat", f"Assento {seat} (chat): {say}", {"seat": seat, "say": say})])
                emit(game.apply(decision.action))
        except (PlayerError, OSError) as err:
            status, error = "failed", str(err)
            emit([Event("error", error, {}, to=())])

    result = Result(status, game.winner, list(game.scores), contaminated, error)
    (out / "result.json").write_text(json.dumps(result.__dict__, ensure_ascii=False, indent=2))
    return result
