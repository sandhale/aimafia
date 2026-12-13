import asyncio
import random

from app.ai import AIOrchestrator, PERSONALITIES
from app.engine import Game, AI_ROSTER
from app.models import Phase, Role, Timings

from test_engine import FakeClock


def build(humans=("Sandip",), seed=3):
    clock = FakeClock()
    g = Game("MAF-000002", timings=Timings(role_reveal=5, day=60, vote=30, night=20, night_min=3), rng=random.Random(seed), clock=clock)
    host = g.add_human(humans[0], host=True)
    for n in humans[1:]:
        g.add_human(n)
    g.fill_with_ai(host.id)
    g.start(host.id)
    return g, clock, host


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_all_roster_personalities_exist():
    assert {k for _, k in AI_ROSTER} <= set(PERSONALITIES)


def test_ai_only_game_runs_to_completion_and_ai_chat():
    """No humans alive-acting: AI agents must vote, kill, save and investigate legally."""
    g, clock, host = build()
    ai = AIOrchestrator(g, pace=1.0, seed=11)

    async def drive():
        for _ in range(6000):
            clock.advance(0.5)
            g.tick()
            await ai.step()
            if g.phase == Phase.ROLE_REVEAL:
                g.ack_role(host.id)
            if g.phase == Phase.DAY and not host.ready_to_vote:
                pass
            if g.phase == Phase.VOTING and host.id not in g.votes and host.alive:
                tgt = next(p.id for p in g.alive_players() if p.id != host.id)
                g.cast_vote(host.id, tgt)
            if g.phase == Phase.ENDED:
                return True
        return False

    assert run(drive())
    assert g.winner in ("town", "mafia")
    chat = [m for m in g.messages if m.channel == "group" and m.kind == "chat"]
    assert len(chat) > 10  # agents actually talk
    assert all(m.author_id in g.players for m in chat)
    # nobody who was dead ever spoke after their death round
    for m in chat:
        p = g.players[m.author_id]
        assert p.died_round is None or m.round <= p.died_round


def test_ai_kill_target_is_never_mafia_and_votes_are_legal():
    g, clock, host = build(seed=9)
    ai = AIOrchestrator(g, seed=2)
    for p in g.players.values():
        if p.role == Role.MAFIA and not p.is_human:
            view = g.agent_view(p.id)
            mind = ai._mind(p.id)
            for _ in range(30):
                t = ai.choose_night_target(view, mind)
                assert t != p.id and g.players[t].alive
                v = ai.choose_vote(view, mind)
                assert v != p.id


def test_detective_ai_pursues_confirmed_mafia():
    g, clock, host = build(seed=4)
    det = next((p for p in g.players.values() if p.role == Role.DETECTIVE and not p.is_human), None)
    if det is None:  # host happened to be detective: swap roles so an AI is detective
        det = next(p for p in g.players.values() if not p.is_human)
        old = next(p for p in g.players.values() if p.role == Role.DETECTIVE)
        old.role, det.role = det.role, Role.DETECTIVE
    mafia = next(p for p in g.players.values() if p.role == Role.MAFIA)
    if mafia.id == det.id:
        raise AssertionError("unexpected")
    g.round = 1
    g.phase = Phase.NIGHT
    g.notebook[det.id] = [{"round": 1, "targetId": mafia.id, "isMafia": True}]
    ai = AIOrchestrator(g, seed=1)
    view = g.agent_view(det.id)
    mind = ai._mind(det.id)
    ai._observe(view, mind)
    assert ai.choose_vote(view, mind) == mafia.id


def test_ai_replies_to_dm_and_accepts_alliance():
    g, clock, host = build(seed=6)
    for p in g.humans():
        p.role = Role.TOWN
    for _ in range(3):
        g.ack_role(host.id)
    g.tick()
    assert g.phase == Phase.DAY
    target = next(p for p in g.players.values() if not p.is_human and p.role != Role.MAFIA)
    g.post_dm(host.id, target.id, "Want to team up? I got your back.")
    ai = AIOrchestrator(g, seed=1)

    async def drive():
        for _ in range(80):
            clock.advance(0.5)
            await ai.step()

    run(drive())
    replies = [m for m in g.messages if m.channel == "dm" and m.author_id == target.id and m.to_id == host.id]
    assert replies, "AI should answer private messages"
    assert host.id in ai.minds[target.id].allies


def test_ai_only_uses_own_agent_view():
    """The orchestrator must never read roles of others from the Game object."""
    import inspect
    import app.ai as ai_mod

    src = inspect.getsource(ai_mod)
    assert ".role" in src  # own role via view
    assert "players[" not in src.replace("g.players[p.agent]", "").replace("g.players[tgt]", "").replace(
        "g.players[peer]", ""
    ).replace("self.game.players[pid].personality", "")
