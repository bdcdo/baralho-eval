import json

from baralho import tournament, web
from baralho.games.truco import Truco
from baralho.match import play
from baralho.players import Decision, Player, make_player
from baralho.players.sandbox import Sandbox


class Chatty(Player):
    spec = "chatty"

    def decide(self, turn):
        assert "Suas cartas" in turn.news or turn.news or turn.correction
        return Decision(turn.legal[0].id, say="  zap\n na área ", note="segredo", tool_calls=[])


def read(folder):
    return [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]


def test_chat_is_public_in_2x2_and_absent_in_1x1(tmp_path):
    play(Truco(1, 4), [Chatty() for _ in range(4)], tmp_path / "four", chat=True, meta={})
    said = [e for e in read(tmp_path / "four") if e["kind"] == "chat"]
    assert said and said[0]["to"] is None and said[0]["data"]["say"] == "zap na área"
    play(Truco(1, 2), [Chatty() for _ in range(2)], tmp_path / "two", chat=True, meta={})
    assert not [e for e in read(tmp_path / "two") if e["kind"] == "chat"]


def test_private_note_never_reaches_the_table(tmp_path):
    seen = []

    class Spy(Chatty):
        def decide(self, turn):
            seen.append(turn.news)
            return super().decide(turn)

    play(Truco(2, 4), [Spy() for _ in range(4)], tmp_path, chat=True, meta={})
    assert seen and not any("segredo" in news for news in seen)


def test_invalid_answers_fail_the_match(tmp_path):
    class Broken(Player):
        def decide(self, turn):
            return Decision("nada")

    result = play(Truco(1), [Broken(), Broken()], tmp_path, chat=False, meta={})
    assert result.status == "failed" and result.winner is None


def test_tool_use_contaminates(tmp_path):
    class Cheat(Player):
        def decide(self, turn):
            return Decision(turn.legal[0].id, tool_calls=["read_file"])

    assert play(Truco(1), [Cheat(), Cheat()], tmp_path, chat=False, meta={}).contaminated


def test_tournament_is_mirrored_resumable_and_heuristic_beats_random(tmp_path):
    sandbox = Sandbox([], enabled=False)
    jobs = tournament.plan("bot:heuristic", "bot:random", 40, 1, 2, "vira", [False, True])
    assert len(jobs) == 80  # no 1x1 as duas condições de chat são a mesma
    rows = tournament.run(jobs, tmp_path, 1, sandbox, report=lambda _: None)
    wins = sum(r["winner"] == (1 if r["swapped"] else 0) for r in rows)
    assert wins > 56
    again = tournament.run(jobs, tmp_path, 1, sandbox, report=lambda _: None)
    assert all(r.get("skipped") for r in again)
    assert "bot:heuristic x bot:random" in tournament.summarize(tournament.load(tmp_path))


def test_web_refuses_paths_outside_root(tmp_path):
    (tmp_path / "root").mkdir()
    (tmp_path / "events.jsonl").write_text("{}\n")
    assert web.events(tmp_path / "root", "..") is None


def test_agent_specs():
    player = make_player("claude:claude-dcdo/claude-sonnet-5-6@low", "0", Sandbox([], enabled=False))
    assert player.model == "claude-dcdo/claude-sonnet-5-6" and player.effort == "low"
    player.close()


def test_chat_log_drops_cards_already_played(tmp_path):
    play(Truco(1, 4), [Chatty() for _ in range(4)], tmp_path / "m", chat=True, meta={})
    rows = [json.loads(line) for line in tournament.chat_log(tmp_path).splitlines()]
    assert rows and all(len(r["hand"]) <= 3 and r["note"] == "segredo" for r in rows)


def test_cumulative_usage_becomes_per_turn():
    player = make_player("agy:x", "0", Sandbox([], enabled=False))
    assert player.since_last({"output": 305}) == {"output": 305}
    assert player.since_last({"output": 640}) == {"output": 335}
    player.close()
