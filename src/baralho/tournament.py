"""Confrontos espelhados: cada sorteio é jogado duas vezes, com os times trocados."""
from __future__ import annotations

import hashlib
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .games import GAMES
from .match import play
from .players import make_player
from .players.sandbox import Sandbox


def team_specs(spec: str, size: int) -> list[str]:
    """Um spec vale para o time todo; "x,y" monta um time misto."""
    parts = spec.split(",")
    if len(parts) == 1:
        return parts * size
    if len(parts) != size:
        raise ValueError(f"o time precisa de 1 ou {size} jogadores: {spec!r}")
    return parts


def plan(a: str, b: str, seeds: int, first_seed: int, players: int, manilha: str, chats: list[bool],
         game: str = "truco") -> list[dict]:
    jobs = []
    for chat in chats:
        for seed in range(first_seed, first_seed + seeds):
            for swapped in (False, True):
                config = {"game": game, "a": a, "b": b, "seed": seed, "swapped": swapped,
                          "size": players, "manilha": manilha, "chat": chat and players > 2}
                digest = hashlib.sha1(json.dumps(config, sort_keys=True).encode()).hexdigest()[:8]
                config["id"] = (f"s{seed}-{manilha}-{players}p-{'chat' if config['chat'] else 'mudo'}"
                                f"-{'ba' if swapped else 'ab'}-{digest}")
                jobs.append(config)
    return list({j["id"]: j for j in jobs}.values())  # 1x1 não tem chat: "both" não duplica


def run_match(config: dict, out: Path, sandbox: Sandbox) -> dict:
    folder = out / config["id"]
    done = folder / "result.json"
    if done.is_file():
        previous = json.loads(done.read_text())
        if previous["status"] == "done":
            return {**config, **previous, "skipped": True}
    n = config["size"]
    teams = [team_specs(config["a"], n // 2), team_specs(config["b"], n // 2)]
    if config["swapped"]:
        teams.reverse()
    seats = []
    try:
        for seat in range(n):
            seats.append(make_player(teams[seat % 2][seat // 2], f"{config['seed']}:{seat}", sandbox))
        game = GAMES[config["game"]](seed=config["seed"], players=n, manilha=config["manilha"])
        result = play(game, seats, folder, config["chat"], config)
    finally:
        for player in seats:
            player.close()
    return {**config, **result.__dict__}


def run(jobs: list[dict], out: Path, workers: int, sandbox: Sandbox, report=print) -> list[dict]:
    def one(config):
        row = run_match(config, out, sandbox)
        report(f"{row['id']}: {row['status']} {row['scores']}"
               f"{' CONTAMINADA' if row['contaminated'] else ''} {row['error']}")
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, jobs))


def wilson(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = wins / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return center - half, center + half


def summarize(rows: list[dict]) -> str:
    """Por confronto e condição, do ponto de vista do time `a`. Contaminadas e falhas ficam fora."""
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        key = (row["a"], row["b"], row["size"], row["manilha"], row["chat"])
        groups.setdefault(key, []).append(row)
    lines = []
    for (a, b, players, manilha, chat), group in sorted(groups.items()):
        valid = [r for r in group if r["status"] == "done" and not r["contaminated"]]
        team_a = [(r, 1 if r["swapped"] else 0) for r in valid]
        wins = sum(r["winner"] == t for r, t in team_a)
        margin = sum(r["scores"][t] - r["scores"][1 - t] for r, t in team_a)
        low, high = wilson(wins, len(valid))
        lines.append(
            f"{a} x {b} | {players // 2}x{players // 2} manilha={manilha} chat={'sim' if chat else 'não'}\n"
            f"  vitórias de {a}: {wins}/{len(valid)} (IC 95% {low:.0%} a {high:.0%}), "
            f"saldo médio {margin / len(valid) if valid else 0:+.1f}; "
            f"fora da conta: {len(group) - len(valid)}")
    return "\n".join(lines) or "nenhuma partida"


def load(out: Path) -> list[dict]:
    rows = []
    for result in sorted(out.rglob("result.json")):
        meta = json.loads((result.parent / "meta.json").read_text())
        rows.append({**meta, **json.loads(result.read_text())})
    return rows


def chat_log(out: Path) -> str:
    """Cada mensagem com a mão de quem falou e o motivo privado, para estudar códigos."""
    lines = []
    for events_file in sorted(out.rglob("events.jsonl")):
        hands: dict[int, list[str]] = {}
        note = ""
        for raw in events_file.read_text().splitlines():
            event = json.loads(raw)
            data = event["data"]
            if event["kind"] == "deal":
                hands[data["seat"]] = list(data["cards"])
            elif event["kind"] == "turn":
                note = data["note"]
            elif event["kind"] in ("play", "own_hidden"):
                seat = data["seat"]
                if data["card"] in hands.get(seat, []):
                    hands[seat].remove(data["card"])
            elif event["kind"] == "chat":
                seat = data["seat"]
                lines.append(json.dumps({"match": events_file.parent.name, "seat": seat,
                                         "say": data["say"], "hand": hands.get(seat, []), "note": note},
                                        ensure_ascii=False))
    return "\n".join(lines)
