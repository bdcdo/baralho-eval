"""Linha de comando: `run`, `report`, `chat` e `watch`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import tournament, web
from .games.truco import MANILHAS
from .players.sandbox import Sandbox


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="baralho", description="LLMs em jogos de baralho")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="joga um confronto espelhado")
    run.add_argument("--a", required=True, help="ex.: claude:claude-haiku-5-5@low, bot:heuristic")
    run.add_argument("--b", required=True)
    run.add_argument("--mode", choices=["1x1", "2x2"], default="1x1")
    run.add_argument("--manilha", choices=MANILHAS, default="vira")
    run.add_argument("--chat", choices=["on", "off", "both"], default="off", help="só vale no 2x2")
    run.add_argument("--seeds", type=int, default=1, help="sorteios; cada um vira 2 partidas")
    run.add_argument("--first-seed", type=int, default=1)
    run.add_argument("--workers", type=int, default=1, help="partidas em paralelo")
    run.add_argument("--out", type=Path, default=Path("runs/default"))
    run.add_argument("--no-sandbox", action="store_true", help="os agentes poderão ler os logs")

    for name, text in (("report", "placar dos confrontos"), ("chat", "mensagens do chat (JSONL)"),
                       ("watch", "interface web para assistir")):
        command = sub.add_parser(name, help=text)
        command.add_argument("dir", type=Path, nargs="?", default=Path("runs"))
        if name == "watch":
            command.add_argument("--port", type=int, default=8800)

    args = parser.parse_args(argv)
    if args.command == "report":
        print(tournament.summarize(tournament.load(args.dir)))
    elif args.command == "chat":
        print(tournament.chat_log(args.dir))
    elif args.command == "watch":
        web.serve(args.dir, args.port)
    else:
        if args.chat != "off" and args.mode == "1x1":
            parser.error("chat só existe no 2x2")
        if args.workers > 1 and "human" in args.a + args.b:
            parser.error("jogador humano exige --workers 1")
        chats = {"on": [True], "off": [False], "both": [False, True]}[args.chat]
        jobs = tournament.plan(args.a, args.b, args.seeds, args.first_seed, int(args.mode[0]) * 2,
                               args.manilha, chats)
        args.out.mkdir(parents=True, exist_ok=True)
        # Os agentes não podem ler o projeto nem a pasta dos logs.
        project = Path(__file__).resolve().parents[2]
        sandbox = Sandbox([args.out.resolve(), project], enabled=not args.no_sandbox)
        rows = tournament.run(jobs, args.out, args.workers, sandbox)
        print(tournament.summarize(rows))
        return 1 if any(r["status"] != "done" for r in rows) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
