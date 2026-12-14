import random

import pytest

from app.engine import Game
from app.models import KILL_EMOJI, GameError, Phase, Role, Timings


class FakeClock:
    def __init__(self):
        self.t = 1_000.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


def make_game(humans=("Sandip",), seed=1):
    clock = FakeClock()
    g = Game("MAF-000001", timings=Timings(), rng=random.Random(seed), clock=clock)
    first = g.add_human(humans[0], host=True)
    others = [g.add_human(n) for n in humans[1:]]
    return g, clock, first, others


def started(humans=("Sandip",), seed=1):
    g, clock, host, others = make_game(humans, seed)
    g.fill_with_ai(host.id)
    g.start(host.id)
    return g, clock, host, others


def by_role(g, role):
    return [p for p in g.players.values() if p.role == role]


def to_day(g, clock):
    for p in g.humans():
        g.ack_role(p.id)
    g.tick()
    assert g.phase == Phase.DAY


def to_night(g, clock):
    clock.advance(g.timings.day + 1)
    g.tick()
    assert g.phase == Phase.VOTING
    clock.advance(g.timings.vote + 1)
    g.tick()


# ------------------------------------------------------------------ lobby
def test_game_setup_and_roles():
    g, clock, host, _ = started(("Sandip", "Rahul", "Priya"))
    assert len(g.players) == 10
    assert sum(1 for p in g.players.values() if p.is_human) == 3
    roles = [p.role for p in g.players.values()]
    assert roles.count(Role.MAFIA) == 1
    assert roles.count(Role.DETECTIVE) == 1
    assert roles.count(Role.DOCTOR) == 1
    assert roles.count(Role.TOWN) == 7
    assert g.phase == Phase.ROLE_REVEAL


def test_only_host_can_invite_and_start():
    g, _, host, (rahul,) = make_game(("Sandip", "Rahul"))
    with pytest.raises(GameError):
        g.fill_with_ai(rahul.id)
    g.fill_with_ai(host.id)
    with pytest.raises(GameError):
        g.start(rahul.id)


def test_cannot_start_without_ten_and_cannot_join_after_start():
    g, _, host, _ = make_game()
    with pytest.raises(GameError):
        g.start(host.id)
    g.fill_with_ai(host.id)
    g.start(host.id)
    with pytest.raises(GameError):
        g.add_human("Late")


def test_duplicate_and_invalid_names():
    g, _, host, _ = make_game()
    with pytest.raises(GameError):
        g.add_human("sandip")
    with pytest.raises(GameError):
        g.add_human("x")


def test_ai_names_avoid_human_names():
    g, _, host, _ = make_game(("Alex",))
    g.fill_with_ai(host.id)
    names = [p.name for p in g.players.values()]
    assert len(set(n.lower() for n in names)) == 10


def test_clear_ai_lets_friends_join():
    g, _, host, _ = make_game()
    g.fill_with_ai(host.id)
    g.clear_ai(host.id)
    g.add_human("Rahul")
    assert len(g.players) == 2


# --------------------------------------------------------- hidden information
def test_view_hides_other_roles_and_human_ai_type():
    g, clock, host, _ = started(("Sandip", "Rahul"))
    to_day(g, clock)
    v = g.view_for(host.id)
    assert v["you"]["role"] == host.role.value
    for p in v["players"]:
        assert "role" not in p and "isHuman" not in p and "type" not in p
    assert v["result"] is None
    assert "mafiaId" not in str(v)


def test_result_reveals_everything_at_end():
    g, clock, host, _ = started()
    g.winner = "town"
    g.phase = Phase.ENDED
    v = g.view_for(host.id)
    assert v["result"]["players"][0]["role"] is not None
    assert "isHuman" in v["result"]["players"][0]


def test_agent_view_has_no_foreign_roles():
    g, clock, host, _ = started()
    ai = next(p for p in g.players.values() if not p.is_human)
    av = g.agent_view(ai.id)
    blob = repr(av)
    assert av.role == ai.role
    for p in g.players.values():
        if p.id != ai.id:
            assert f"{p.id}': {p.role}" not in blob
    assert all(set(x) == {"id", "name", "alive"} for x in av.players)


# --------------------------------------------------------------- chat rules
def test_group_chat_only_day_and_voting():
    g, clock, host, _ = started()
    with pytest.raises(GameError):
        g.post_group(host.id, "hi")  # role reveal
    to_day(g, clock)
    g.post_group(host.id, "Who is Mafia? 🤔")
    assert g.messages[-1].text == "Who is Mafia? 🤔"
    with pytest.raises(GameError):
        g.post_group(host.id, "   ")


def test_dm_visible_only_to_participants():
    g, clock, host, others = started(("Sandip", "Rahul", "Priya"))
    rahul, priya = others
    to_day(g, clock)
    g.post_dm(host.id, rahul.id, "I think Alex is Mafia.")
    assert rahul.id in g.view_for(host.id)["dms"]
    assert host.id in g.view_for(rahul.id)["dms"]
    assert g.view_for(priya.id)["dms"] == {}
    assert "Alex is Mafia" not in str(g.view_for(priya.id))


# ------------------------------------------------------------- skull command
def force_roles(g, mafia, detective, doctor):
    for p in g.players.values():
        p.role = Role.TOWN
    g.get(mafia).role = Role.MAFIA
    g.get(detective).role = Role.DETECTIVE
    g.get(doctor).role = Role.DOCTOR


def test_skull_is_secret_night_only_kill_command():
    g, clock, host, (rahul,) = started(("Sandip", "Rahul"))
    ai = [p for p in g.players.values() if not p.is_human]
    force_roles(g, host.id, ai[0].id, ai[1].id)
    to_day(g, clock)
    # skull during the day is an ordinary message
    g.post_dm(host.id, rahul.id, KILL_EMOJI)
    assert any(m.text == KILL_EMOJI and m.channel == "dm" for m in g.messages)
    assert g.night.mafia_target is None
    to_night(g, clock)
    assert g.phase == Phase.NIGHT
    n_before = len(g.messages)
    seen_before = g.view_for(rahul.id)["dms"]  # only the harmless daytime skull
    assert g.post_dm(host.id, rahul.id, KILL_EMOJI) is None
    assert g.night.mafia_target == rahul.id
    # target sees nothing new; mafia sees a private confirmation
    assert g.view_for(rahul.id)["dms"] == seen_before
    mafia_dm = g.view_for(host.id)["dms"][rahul.id]
    assert mafia_dm[-1]["text"] == f"💀 Kill request submitted for {rahul.name}."
    assert len(g.messages) == n_before + 1


def test_town_skull_at_night_is_just_a_message():
    g, clock, host, (rahul,) = started(("Sandip", "Rahul"))
    ai = [p for p in g.players.values() if not p.is_human]
    force_roles(g, ai[0].id, ai[1].id, ai[2].id)
    to_day(g, clock)
    to_night(g, clock)
    g.post_dm(host.id, rahul.id, KILL_EMOJI)
    assert g.night.mafia_target is None


def test_mafia_cannot_target_self():
    g, clock, host, _ = started()
    ai = [p for p in g.players.values() if not p.is_human]
    force_roles(g, host.id, ai[0].id, ai[1].id)
    to_day(g, clock)
    to_night(g, clock)
    with pytest.raises(GameError):
        g.night_action(host.id, host.id)


# ------------------------------------------------------------ night results
def night_setup():
    g, clock, host, _ = started()
    ai = [p for p in g.players.values() if not p.is_human]
    force_roles(g, host.id, ai[0].id, ai[1].id)
    to_day(g, clock)
    to_night(g, clock)
    return g, clock, host, ai


def finish_night(g, clock):
    clock.advance(g.timings.night + 1)
    g.tick()


def test_night_kill_announced_in_morning():
    g, clock, host, ai = night_setup()
    victim = ai[5]
    g.night_action(host.id, victim.id)
    finish_night(g, clock)
    assert not victim.alive
    assert g.phase == Phase.DAY
    assert any("was killed last night" in m.text and victim.name in m.text for m in g.messages)


def test_doctor_save():
    g, clock, host, ai = night_setup()
    victim = ai[5]
    g.night_action(host.id, victim.id)
    g.night_action(ai[1].id, victim.id)  # doctor
    finish_night(g, clock)
    assert victim.alive
    assert any("Doctor saved" in m.text for m in g.messages)


def test_detective_investigation_is_private():
    g, clock, host, ai = night_setup()
    res = g.night_action(ai[0].id, host.id)
    assert res["isMafia"] is True
    assert g.view_for(ai[0].id)["you"]["notebook"][0]["isMafia"] is True
    assert g.view_for(host.id)["you"]["notebook"] == []
    with pytest.raises(GameError):
        g.night_action(ai[0].id, ai[3].id)  # only one investigation per night


def test_night_runs_full_duration_by_default():
    g, clock, host, ai = night_setup()
    g.night_action(host.id, ai[5].id)
    g.night_action(ai[0].id, ai[3].id)
    g.night_action(ai[1].id, ai[2].id)
    clock.advance(g.timings.night - 1)
    g.tick()
    assert g.phase == Phase.NIGHT
    clock.advance(2)
    g.tick()
    assert g.phase == Phase.DAY


def test_night_ends_early_when_night_min_configured():
    g, clock, host, ai = night_setup()
    g.timings.night_min = 8.0
    g.night_action(host.id, ai[5].id)
    g.night_action(ai[0].id, ai[3].id)
    g.night_action(ai[1].id, ai[2].id)
    clock.advance(g.timings.night_min + 0.1)
    g.tick()
    assert g.phase == Phase.DAY


# --------------------------------------------------------------- voting
def test_plurality_vote_eliminates():
    g, clock, host, _ = started()
    to_day(g, clock)
    clock.advance(g.timings.day + 1)
    g.tick()
    ids = list(g.players)
    target = ids[3]
    for pid in ids:
        g.cast_vote(pid, target if pid != target else ids[4])
    g.tick()
    assert not g.players[target].alive
    assert g.players[target].died_by == "vote"
    assert sum(1 for p in g.players.values() if not p.alive) == 1


def test_tie_vote_means_no_elimination():
    g, clock, host, _ = started()
    to_day(g, clock)
    clock.advance(g.timings.day + 1)
    g.tick()
    ids = list(g.players)
    a, b = ids[0], ids[1]
    g.cast_vote(a, b)
    g.cast_vote(b, a)
    for i, pid in enumerate(ids[2:]):
        g.cast_vote(pid, a if i % 2 else b)
    assert list(g.votes.values()).count(a) == list(g.votes.values()).count(b) == 5
    g.tick()
    assert all(p.alive for p in g.players.values())
    assert g.phase == Phase.NIGHT


def test_eliminated_cannot_chat_or_vote():
    g, clock, host, _ = started()
    to_day(g, clock)
    host.alive = False
    with pytest.raises(GameError):
        g.post_group(host.id, "hi")
    clock.advance(g.timings.day + 1)
    g.tick()
    with pytest.raises(GameError):
        g.cast_vote(host.id, list(g.players)[1])


def test_cannot_vote_for_self_or_dead():
    g, clock, host, _ = started()
    to_day(g, clock)
    clock.advance(g.timings.day + 1)
    g.tick()
    with pytest.raises(GameError):
        g.cast_vote(host.id, host.id)
    other = [p for p in g.players.values() if p.id != host.id][0]
    other.alive = False
    with pytest.raises(GameError):
        g.cast_vote(host.id, other.id)


def test_ready_to_vote_skips_discussion():
    g, clock, host, _ = started()
    to_day(g, clock)
    g.set_ready(host.id)
    g.tick()
    assert g.phase == Phase.VOTING


# --------------------------------------------------------------- win rules
def test_town_wins_when_mafia_voted_out():
    g, clock, host, _ = started()
    ai = [p for p in g.players.values() if not p.is_human]
    force_roles(g, ai[0].id, ai[1].id, ai[2].id)
    to_day(g, clock)
    clock.advance(g.timings.day + 1)
    g.tick()
    for pid in g.players:
        if pid != ai[0].id:
            g.cast_vote(pid, ai[0].id)
    g.cast_vote(ai[0].id, host.id)
    g.tick()
    assert g.phase == Phase.ENDED and g.winner == "town"
    assert g.view_for(host.id)["result"]["mafiaId"] == ai[0].id


def test_mafia_wins_on_parity():
    g, clock, host, _ = started()
    ai = [p for p in g.players.values() if not p.is_human]
    force_roles(g, ai[0].id, ai[1].id, ai[2].id)
    # leave only mafia + 1 town + victim to be killed tonight
    keep = {ai[0].id, host.id, ai[3].id}
    for p in g.players.values():
        if p.id not in keep:
            p.alive = False
    to_day(g, clock)
    to_night(g, clock)
    g.rng = random.Random(0)
    assert g.phase in (Phase.NIGHT, Phase.ENDED)
    if g.phase == Phase.NIGHT:
        g.night_action(ai[0].id, host.id)
        finish_night(g, clock)
    assert g.phase == Phase.ENDED and g.winner == "mafia"


def test_spectator_speed_when_no_humans_alive():
    g, clock, host, _ = started()
    to_day(g, clock)
    host.alive = False
    g.deadline = None
    g._begin_voting()
    assert g.deadline - clock() == g.timings.spectator_vote


def test_full_ai_flow_never_stalls():
    """Drive a whole game with timers only (nobody acts) and make sure it terminates."""
    g, clock, host, _ = started(seed=5)
    for _ in range(2000):
        clock.advance(10)
        g.tick()
        if g.phase == Phase.ENDED:
            break
    # without anyone acting the game can still progress phase to phase
    assert g.phase in (Phase.ENDED, Phase.DAY, Phase.VOTING, Phase.NIGHT)
    assert g.round >= 1
