import random

import pytest

from baralho.cards import Card
from baralho.games.truco import MANILHAS, Truco


@pytest.mark.parametrize("players", [2, 4])
@pytest.mark.parametrize("manilha", MANILHAS)
def test_random_matches_terminate(players, manilha):
    for seed in range(150):
        game, rng = Truco(seed, players, manilha), random.Random(seed)
        events = game.start()
        for _ in range(3000):
            if game.is_over:
                break
            events += game.apply(rng.choice(game.legal_actions()).id)
        assert game.is_over and max(game.scores) == 12
        assert events[-1].kind == "match_end"


def test_same_seed_same_cards_whatever_is_played():
    a, b = Truco(7, 4), Truco(7, 4)
    a.start(), b.start()
    a.apply("raise"), a.apply("run")
    for _ in range(4):
        b.apply(b.legal_actions()[0].id)
    while b.hand_no == 0:
        b.apply(b.legal_actions()[0].id)
    assert a.hand_no == 1 and a.hands == b.hands


def test_manilha_variants():
    game = Truco(1, 2, "vira")
    game.start()
    game.vira = Card("3", "O")  # manilha é o 4
    assert game.strength(Card("4", "P")) > game.strength(Card("4", "O")) > game.strength(Card("3", "P"))
    fixa = Truco(1, 2, "fixa")
    fixa.start()
    order = ["4P", "7C", "AE", "7O", "3P"]
    powers = [fixa.strength(Card(c[0], c[1])) for c in order]
    assert powers == sorted(powers, reverse=True)
    none = Truco(1, 2, "nenhuma")
    none.start()
    assert none.strength(Card("4", "P")) < none.strength(Card("5", "O"))


def test_only_the_owner_sees_the_deal():
    game = Truco(3, 4)
    for event in game.start():
        if event.kind == "deal":
            assert event.to == (event.data["seat"],)
    assert game.observation(0)["team_hands"] == {}


def test_raise_and_run_pays_previous_stake():
    game = Truco(2, 2)
    game.start()
    seat = game.current_seat()
    game.apply("raise")
    game.apply("raise")  # o outro aumenta para 6
    assert game.current_seat() == seat
    game.apply("run")
    assert game.scores[1 - game.team_of(seat)] == 3


def test_same_team_cannot_raise_twice():
    game = Truco(2, 2)
    game.start()
    game.apply("raise"), game.apply("accept")
    assert "raise" not in {a.id for a in game.legal_actions()}


@pytest.mark.parametrize("tricks,expected", [
    ([0, 0], 0), ([0, 1], "open"), ([0, 1, 1], 1), ([None, 1], 1), ([0, None], 0),
    ([0, 1, None], 0), ([None, None], "open"), ([None, None, 1], 1), ([None, None, None], None),
])
def test_tie_rules(tricks, expected):
    game = Truco()
    game.tricks = tricks
    assert game._hand_winner() == expected


def test_mao_de_onze():
    game = Truco(5, 4)
    game.scores = [11, 4]
    events = game.start()
    assert any(e.kind == "eleven" and e.to == (0, 2) for e in events)
    assert game.team_of(game.current_seat()) == 0
    assert set(game.observation(0)["team_hands"]) == {0, 2}
    assert game.observation(1)["team_hands"] == {}
    game.apply("accept")
    assert game.stake == 3 and "raise" not in {a.id for a in game.legal_actions()}
