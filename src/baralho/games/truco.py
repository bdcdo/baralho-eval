"""Truco brasileiro, 1x1 ou 2x2.

Variantes de manilha:
- "vira": a carta virada define a manilha (o valor seguinte), como no paulista;
- "fixa": 4♣ > 7♥ > A♠ > 7♦, como no mineiro;
- "nenhuma": vale só a ordem das cartas.
"""
from __future__ import annotations

from typing import Any

from ..cards import Card, shuffled
from ..game import Action, Event, Game

RANKS = "4567QJKA23"  # da mais fraca para a mais forte
FIXED = {"4P": 4, "7C": 3, "AE": 2, "7O": 1}
MANILHAS = ("vira", "fixa", "nenhuma")
TARGET = 12


class Truco(Game):
    name = "truco"

    def __init__(self, seed: int | str = 0, players: int = 2, manilha: str = "vira",
                 stakes: tuple[int, ...] = (1, 3, 6, 9, 12)):
        if players not in (2, 4):
            raise ValueError("truco aceita 2 ou 4 jogadores")
        if manilha not in MANILHAS:
            raise ValueError(f"manilha deve ser uma de {MANILHAS}")
        self.seed, self.n_seats, self.manilha, self.stakes = seed, players, manilha, tuple(stakes)
        self.scores = [0, 0]
        self.hand_no = 0
        self.hands: list[list[Card]] = []
        self.vira: Card | None = None

    def team_of(self, seat: int) -> int:
        return seat % 2

    # ---- distribuição

    def start(self) -> list[Event]:
        return self._deal()

    def _deal(self) -> list[Event]:
        n = self.n_seats
        # A semente de cada mão não depende das jogadas: partidas espelhadas recebem as mesmas cartas.
        deck = shuffled(RANKS, f"{self.seed}:{self.hand_no}")
        dealer = self.hand_no % n
        self.first = (dealer + 1) % n
        self.hands = [deck[3 * i: 3 * i + 3] for i in range(n)]
        self.vira = deck[3 * n] if self.manilha == "vira" else None
        self.stake_step = 0
        self.raiser: int | None = None  # time que fez o último pedido aceito
        self.pending: int | None = None  # degrau pedido e ainda sem resposta
        self.resume_seat: int | None = None
        self.table: list[tuple[int, Card, bool]] = []
        self.tricks: list[int | None] = []
        self.turn = self.first
        eleven = [t for t in (0, 1) if self.scores[t] == TARGET - 1]
        self.deciding: int | None = eleven[0] if len(eleven) == 1 else None
        self.no_raise = bool(eleven)

        vira = f" Vira: {self.vira}." if self.vira else ""
        events = [Event(
            "hand_start",
            f"Mão {self.hand_no + 1}. Placar: time A {self.scores[0]}, time B {self.scores[1]}."
            f"{vira} Assento {self.first} começa.",
            {"hand": self.hand_no + 1, "vira": self.vira.code if self.vira else None,
             "scores": list(self.scores), "first": self.first},
        )]
        for seat, cards in enumerate(self.hands):
            events.append(Event("deal", f"Suas cartas: {' '.join(map(str, cards))}.",
                                {"seat": seat, "cards": [c.code for c in cards]}, to=(seat,)))
        if self.deciding is not None:
            mates = tuple(s for s in range(n) if self.team_of(s) == self.deciding)
            self.turn = next(s % n for s in range(self.first, self.first + n)
                             if self.team_of(s % n) == self.deciding)
            shown = "; ".join(f"assento {s}: {' '.join(map(str, self.hands[s]))}" for s in mates)
            events.append(Event("eleven", f"Mão de onze do seu time. Cartas do time: {shown}.",
                                {"team": self.deciding}, to=mates))
        return events

    # ---- força das cartas

    def strength(self, card: Card) -> int:
        if self.manilha == "vira":
            assert self.vira is not None
            if card.rank == RANKS[(RANKS.index(self.vira.rank) + 1) % len(RANKS)]:
                return 100 + "OECP".index(card.suit)
        elif self.manilha == "fixa" and card.code in FIXED:
            return 100 + FIXED[card.code]
        return RANKS.index(card.rank)

    # ---- jogadas

    @property
    def is_over(self) -> bool:
        return max(self.scores) >= TARGET

    @property
    def stake(self) -> int:
        return self.stakes[self.stake_step]

    def current_seat(self) -> int:
        return self.turn

    def legal_actions(self) -> list[Action]:
        if self.is_over:
            return []
        if self.deciding is not None:
            return [Action("accept", "jogar a mão de onze (vale 3)"),
                    Action("run", "correr (o adversário ganha 1)")]
        team = self.team_of(self.turn)
        if self.pending is not None:
            actions = [Action("accept", f"aceitar: a mão passa a valer {self.stakes[self.pending]}"),
                       Action("run", f"correr: o adversário ganha {self.stake}")]
            if self.pending + 1 < len(self.stakes):
                actions.append(Action("raise", f"aumentar para {self.stakes[self.pending + 1]}"))
            return actions
        actions = []
        for card in self.hands[self.turn]:
            actions.append(Action(f"play {card.code}", f"jogar {card}"))
            if self.tricks:
                actions.append(Action(f"hide {card.code}", f"jogar {card} virada para baixo"))
        if not self.no_raise and self.raiser != team and self.stake_step + 1 < len(self.stakes):
            actions.append(Action("raise", f"pedir {self.stakes[self.stake_step + 1]} (truco/aumento)"))
        return actions

    def apply(self, action_id: str) -> list[Event]:
        if action_id not in {a.id for a in self.legal_actions()}:
            raise ValueError(f"jogada ilegal: {action_id!r}")
        seat, team, n = self.turn, self.team_of(self.turn), self.n_seats
        who = f"Assento {seat}"

        if self.deciding is not None:
            self.deciding = None
            if action_id == "run":
                return [Event("run", f"{who} correu da mão de onze.", {"seat": seat}),
                        *self._finish(1 - team, 1)]
            self.stake_step, self.turn = 1, self.first
            return [Event("accept", f"{who} decidiu jogar a mão de onze.", {"seat": seat, "stake": self.stake})]

        if action_id == "raise":
            if self.pending is None:
                self.pending, self.resume_seat = self.stake_step + 1, seat
            else:  # aumentar aceita o pedido anterior
                self.stake_step, self.pending = self.pending, self.pending + 1
            self.raiser = team
            self.turn = (seat + 1) % n
            return [Event("raise", f"{who} pediu {self.stakes[self.pending]}!",
                          {"seat": seat, "stake": self.stakes[self.pending]})]

        if action_id == "accept":
            assert self.pending is not None and self.resume_seat is not None
            self.stake_step, self.pending = self.pending, None
            self.turn = self.resume_seat
            return [Event("accept", f"{who} aceitou. A mão vale {self.stake}.",
                          {"seat": seat, "stake": self.stake})]

        if action_id == "run":
            return [Event("run", f"{who} correu.", {"seat": seat}), *self._finish(1 - team, self.stake)]

        verb, code = action_id.split()
        card = next(c for c in self.hands[seat] if c.code == code)
        hidden = verb == "hide"
        self.hands[seat].remove(card)
        self.table.append((seat, card, hidden))
        events = [Event("play", f"{who} jogou {'uma carta virada' if hidden else card}.",
                        {"seat": seat, "card": None if hidden else code, "hidden": hidden})]
        if hidden:
            events.append(Event("own_hidden", f"Você jogou {card} virada.",
                                {"seat": seat, "card": code}, to=(seat,)))
        if len(self.table) < n:
            self.turn = (seat + 1) % n
            return events
        return events + self._end_trick()

    def _end_trick(self) -> list[Event]:
        power = {s: (-1 if hidden else self.strength(c)) for s, c, hidden in self.table}
        best = max(power.values())
        top = [s for s, p in power.items() if p == best]
        teams = {self.team_of(s) for s in top}
        winner = teams.pop() if len(teams) == 1 else None
        leader = top[0] if winner is not None else self.table[0][0]
        self.tricks.append(winner)
        self.table = []
        self.turn = leader
        label = "empate" if winner is None else f"time {'AB'[winner]} (assento {leader})"
        events = [Event("trick_end", f"Vaza {len(self.tricks)}: {label}.",
                        {"winner": winner, "leader": leader})]
        decided = self._hand_winner()
        if decided == "open":
            return events
        if decided is None:
            return events + self._finish(None, 0)
        return events + self._finish(decided, self.stake)

    def _hand_winner(self) -> int | str | None:
        """Time vencedor, None se as três vazas empataram, ou "open" se a mão continua."""
        t = self.tricks
        for team in (0, 1):
            if t.count(team) == 2:
                return team
        if len(t) >= 2:
            if t[0] is None:  # primeira empatada: decide a próxima vaza com vencedor
                won = next((x for x in t[1:] if x is not None), None)
                if won is not None:
                    return won
            elif None in t[1:]:  # empate depois: leva quem fez a primeira
                return t[0]
        return None if len(t) == 3 else "open"

    def _finish(self, team: int | None, points: int) -> list[Event]:
        if team is None:
            text = "Três empates: ninguém pontua."
        else:
            self.scores[team] = min(TARGET, self.scores[team] + points)
            text = f"Time {'AB'[team]} ganha {points}."
        text += f" Placar: A {self.scores[0]} x B {self.scores[1]}."
        events = [Event("hand_end", text, {"winner": team, "points": points, "scores": list(self.scores)})]
        self.hand_no += 1
        if self.is_over:
            events.append(Event("match_end", f"Fim: time {'AB'[self.winner]} venceu.",
                                {"winner": self.winner, "scores": list(self.scores)}))
            return events
        return events + self._deal()

    # ---- visão e regras

    def observation(self, seat: int) -> dict[str, Any]:
        eleven_view = self.deciding == self.team_of(seat)
        return {
            "seat": seat,
            "team": self.team_of(seat),
            "players": self.n_seats,
            "hand": list(self.hands[seat]),
            "team_hands": {s: list(h) for s, h in enumerate(self.hands)
                           if eleven_view and self.team_of(s) == self.team_of(seat)},
            "vira": self.vira,
            "table": [(s, None if hidden else c, hidden) for s, c, hidden in self.table],
            "tricks": list(self.tricks),
            "scores": list(self.scores),
            "stake": self.stake,
            "pending": None if self.pending is None else self.stakes[self.pending],
            "deciding": self.deciding,
        }

    def rules(self) -> str:
        teams = ("Assentos 0 e 2 formam o time A; 1 e 3, o time B." if self.n_seats == 4
                 else "Assento 0 é o time A; assento 1, o time B.")
        manilha = {
            "vira": "A vira define a manilha: o valor seguinte na ordem. Entre manilhas: ♦ < ♠ < ♥ < ♣.",
            "fixa": "Manilhas fixas, da mais forte à mais fraca: 4♣, 7♥, A♠, 7♦.",
            "nenhuma": "Não há manilha: vale só a ordem das cartas.",
        }[self.manilha]
        return (
            f"Truco brasileiro com {self.n_seats} jogadores. {teams} Vence quem fizer {TARGET} pontos.\n"
            "Baralho de 40 cartas. Ordem, da mais fraca à mais forte: 4 5 6 7 Q J K A 2 3. "
            f"{manilha}\n"
            "Cada um recebe 3 cartas; a mão é melhor de 3 vazas. A partir da 2ª vaza pode-se jogar "
            "carta virada, que perde de qualquer carta aberta. Vaza empatada: quem a abriu abre a próxima. "
            "Empate na 1ª: decide a próxima vaza com vencedor. Empate na 2ª ou 3ª: leva quem fez a 1ª. "
            "Três empates: ninguém pontua.\n"
            f"A mão vale {self.stakes[0]} e pode subir para {', '.join(map(str, self.stakes[1:]))}. "
            "Na sua vez, antes de jogar, você pode pedir aumento; o próximo adversário aceita, corre ou "
            "aumenta. O mesmo time não aumenta duas vezes seguidas.\n"
            "Mão de onze: o time com 11 vê as cartas do time e decide jogar (vale 3) ou correr (1 ponto "
            "para o outro). Com 11 de qualquer lado não há truco."
        )
