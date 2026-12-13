"""AI personality + chat tuning."""
import asyncio
import random
import re

from app.ai import AIOrchestrator, PERSONALITIES
from app.models import Phase, Role
from app.phrases import INTENT_HINT, P, T, VOICE, stylize
from test_ai import build, run


def day_game(seed=6):
    g, clock, host = build(seed=seed)
    for p in g.humans():
        p.role = Role.TOWN
    g.ack_role(host.id)
    g.tick()
    assert g.phase == Phase.DAY
    return g, clock, host


def test_every_template_formats_and_every_personality_has_a_voice():
    for pool in [T] + list(P.values()):
        for intent, lines in pool.items():
            assert lines, intent
            for line in lines:
                out = line.format(t="Ava", p="Noah", me="Alex")
                assert out and "{" not in out
    assert set(VOICE) == set(PERSONALITIES)
    assert set(T) <= set(INTENT_HINT) | {"reaction"}  # every intent explains itself to the LLM


def test_personalities_sound_different():
    """Each personality contributes its own lines for the core intents."""
    for key in PERSONALITIES:
        assert P[key].get("accuse"), key
    pools = {key: {l for lines in P[key].values() for l in lines} for key in PERSONALITIES}
    keys = list(pools)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            assert not pools[a] & pools[b]


def test_stylize_matches_personality():
    lowered = sum(stylize("Who is it, Ava?", "quiet", random.Random(i)) == "who is it, ava?" for i in range(40))
    assert lowered > 15
    assert any(stylize("Nope.", "aggressive", random.Random(i)) == "Nope!" for i in range(40))
    assert any(stylize("Wait, really.", "reactive", random.Random(i)).startswith("WAIT") for i in range(40))
    assert all(stylize("Careful now.", "analytical", random.Random(i)) == "Careful now." for i in range(40))


def test_ai_text_varies_and_does_not_repeat_itself():
    g, clock, host = day_game()
    ai = AIOrchestrator(g, seed=2)
    agent = next(p for p in g.players.values() if not p.is_human)
    view = g.agent_view(agent.id)
    mind = ai._mind(agent.id)
    target = next(p.id for p in g.players.values() if p.id not in (agent.id, host.id))
    lines = [ai.compose(view, mind, "accuse", {"t": target}) for _ in range(8)]
    assert len(set(lines)) >= 6


def test_chime_in_is_bounded_and_never_chains():
    g, clock, host = day_game()
    g.post_group(host.id, "I think Ava is suspicious, what do you all think?")
    ai = AIOrchestrator(g, seed=3)

    async def drive():
        for _ in range(60):  # 30 simulated seconds
            clock.advance(0.5)
            await ai.step()

    run(drive())
    first = next(m for m in g.messages if m.author_id == host.id)
    chimes = [m for m in g.messages if m.id in ai._chime_ids]
    assert len(chimes) <= 2 * 3  # <=2 per message and only a few messages in 30s
    assert ai._chimed[first.id] <= 2
    # a chime is never itself reacted to
    assert all(ai._chimed[m.id] == 0 for m in chimes)


def test_mafia_bluffs_a_detective_claim_under_pressure_and_detective_calls_it():
    g, clock, host = day_game(seed=7)
    ai = AIOrchestrator(g, seed=4)
    g.round = 2
    mafia = next(p for p in g.players.values() if p.role == Role.MAFIA and not p.is_human)
    acc = [p.id for p in g.players.values() if p.id not in (mafia.id, host.id)][:3]
    view = g.agent_view(mafia.id)
    mind = ai._mind(mafia.id)
    for a in acc:
        mind.accusers[mafia.id].add(a)
    seen = set()
    for _ in range(80):
        mind.first_spoke = True
        mind.faked = False
        intent, ctx = ai._pick_spontaneous(view, mind)
        if intent == "claim_mafia":
            assert ctx.get("fake") and ctx["t"] in acc  # names an accuser, never a fellow Mafia
            seen.add(intent)
            assert mind.faked
    assert "claim_mafia" in seen

    det = next((p for p in g.players.values() if p.role == Role.DETECTIVE and not p.is_human), None)
    if det is None:  # host was dealt Detective: hand the role to an AI
        det = next(p for p in g.players.values() if not p.is_human and p.role == Role.TOWN)
        old = next(p for p in g.players.values() if p.role == Role.DETECTIVE)
        old.role, det.role = Role.TOWN, Role.DETECTIVE
    dview = g.agent_view(det.id)
    dmind = ai._mind(det.id)
    dmind.claims[mafia.id] = "detective"
    ai._observe(dview, dmind)
    assert dmind.suspicion[mafia.id] >= 3.0  # the real Detective knows the claim is false
    got = {ai._pick_spontaneous(dview, dmind)[0] for _ in range(60)}
    assert "counter_claim" in got


def test_conflicting_detective_claims_make_everyone_suspicious_of_both():
    g, clock, host = day_game()
    ai = AIOrchestrator(g, seed=5)
    town = next(p for p in g.players.values() if not p.is_human and p.role == Role.TOWN)
    a, b = [p for p in g.players.values() if p.id not in (town.id, host.id)][:2]
    view = g.agent_view(town.id)
    mind = ai._mind(town.id)
    mind.claims[a.id] = mind.claims[b.id] = "detective"
    before = (mind.suspicion[a.id], mind.suspicion[b.id])
    ai._observe(view, mind)
    assert mind.suspicion[a.id] > before[0] and mind.suspicion[b.id] > before[1]


def test_a_detectives_claim_carries_weight_with_town():
    g, clock, host = day_game()
    ai = AIOrchestrator(g, seed=5)
    town = next(p for p in g.players.values() if not p.is_human and p.role == Role.TOWN)
    claimant, victim = [p for p in g.players.values() if p.id not in (town.id, host.id)][:2]
    view = g.agent_view(town.id)
    mind = ai._mind(town.id)
    plain = ai._mind("other")  # control: same accusation without the claim
    ai._learn_from_text(view, mind, claimant.id, f"I'm the Detective and {victim.name} is Mafia", 1, 1.0, False)
    ai._learn_from_text(view, plain, claimant.id, f"{victim.name} is Mafia", 1, 1.0, False)
    assert mind.suspicion[victim.id] > plain.suspicion[victim.id] + 0.5


def test_typing_takes_human_time_only_in_live_mode():
    g, clock, host = day_game()
    import time

    quiet = AIOrchestrator(g, pace=1.0)
    live = AIOrchestrator(g, pace=0.1, typing=True)  # 10x faster than real life, to keep the test short
    mind = live._mind("a")
    mind.cps = 4.0
    t0 = time.monotonic()
    run(quiet._typing_pause(quiet._mind("a"), "x" * 80, time.monotonic()))
    assert time.monotonic() - t0 < 0.2
    t0 = time.monotonic()
    run(live._typing_pause(mind, "x" * 40, time.monotonic()))  # (40 chars / 4 cps + 0.6-1.6s) * 0.1
    assert 0.9 < time.monotonic() - t0 < 2.0
    t0 = time.monotonic()
    run(live._typing_pause(mind, "x" * 40, time.monotonic() - 5))  # time already spent waiting for the LLM counts
    assert time.monotonic() - t0 < 0.2


def test_agents_read_then_think_before_typing():
    g, clock, host = day_game()
    ai = AIOrchestrator(g, seed=2)
    agent = next(p for p in g.players.values() if not p.is_human)
    mind = ai._mind(agent.id)
    assert 3.0 <= mind.cps <= 6.0  # a human typing speed
    g.post_group(host.id, " ".join(["word"] * 40))
    view = g.agent_view(agent.id)
    first = ai._human_delay(view, mind, "reply")  # has to read 40 new words (capped at 9s) and think
    again = ai._human_delay(view, mind, "reply")  # nothing new to read the second time
    assert first >= 9.0 + 2.5 - 1e-9
    assert again <= 1.0 + 6.0 + 1e-9
    assert again < first
    # quick reactions are quicker than considered accusations
    quick = max(ai._human_delay(view, mind, "reaction", words=0) for _ in range(30))
    heavy = min(ai._human_delay(view, mind, "accuse", words=0) for _ in range(30))
    assert quick < heavy


def test_live_agents_type_in_the_background_and_can_be_cancelled():
    from app.ai import Pending

    g, clock, host = day_game()
    agent, other = [p for p in g.players.values() if not p.is_human][:2]
    ai = AIOrchestrator(g, pace=0.1, typing=True, seed=3)
    ai._mind(agent.id).cps = 20.0

    def pending():
        return Pending(clock(), agent.id, "group", g.phase, g.round, "accuse", {"t": other.id})

    async def scenario():
        ai._spawn(pending())
        assert ai._has_pending(agent.id, ("group",))  # still typing: nobody else is blocked
        assert not [m for m in g.messages if m.author_id == agent.id]
        await asyncio.gather(*list(ai._tasks))
        assert [m for m in g.messages if m.author_id == agent.id]
        assert not ai._has_pending(agent.id, ("group",))
        before = len(g.messages)
        ai._spawn(pending())
        ai.cancel()  # the room was closed mid-sentence
        await asyncio.gather(*list(ai._tasks), return_exceptions=True)
        assert len(g.messages) == before

    run(scenario())


def test_agents_follow_the_thread_of_the_conversation():
    g, clock, host = day_game()
    ai = AIOrchestrator(g, seed=2)
    agent, other = [p for p in g.players.values() if not p.is_human][:2]
    g.post_group(host.id, f"I think {other.name} is the Mafia")
    mind = ai._mind(agent.id)
    opt = ai._topic_option(g.agent_view(agent.id), mind)
    assert opt is not None and opt[2]["t"] == other.id and opt[0].startswith("chime_")
    clock.advance(120)  # the conversation has moved on
    assert ai._topic_option(g.agent_view(agent.id), mind) is None


def test_llm_prompt_carries_what_the_agent_remembers():
    import json

    import httpx

    from app.llm import LLMClient

    g, clock, host = day_game()
    seen = {}

    def handler(request):
        seen["prompt"] = json.loads(request.content)["messages"][1]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok then"}}]})

    llm = LLMClient("k", "http://llm.test/v1", "m", transport=httpx.MockTransport(handler))
    ai = AIOrchestrator(g, llm=llm, seed=1)
    agent, friend, other = [p for p in g.players.values() if not p.is_human][:3]
    g._system("☀️ Good morning!\nSomebody was killed in the night.", "announce")
    g.post_group(host.id, f"{other.name} looks like the Mafia to me")
    g.post_dm(host.id, agent.id, "let's team up against them")
    mind = ai._mind(agent.id)
    mind.allies.add(friend.id)
    mind.suspicion[other.id] = 2.0
    view = g.agent_view(agent.id)
    text = run(ai._polish(view, mind, "accuse", f"I suspect {other.name}", False))
    prompt = seen["prompt"]
    assert text == "ok then"
    assert "Story so far" in prompt and "was killed in the night" in prompt  # earlier events
    assert f"you most suspect {other.name}" in prompt and f"you trust {friend.name}" in prompt  # its own read
    assert "Private chats you had" in prompt and "team up" in prompt  # private conversations
    assert f"{other.name} looks like the Mafia" in prompt  # the latest thread

def test_asking_for_an_opinion_is_not_an_accusation():
    g, clock, host = day_game()
    ai = AIOrchestrator(g, seed=5)
    agent = next(p for p in g.players.values() if not p.is_human and p.role == Role.TOWN)
    view = g.agent_view(agent.id)
    mind = ai._mind(agent.id)
    ai._learn_from_text(view, mind, host.id, f"{agent.name}, who would you vote for?", 1, 1.0, False)
    assert not mind.open_accusations
    assert host.id not in mind.accusers[agent.id]
    ai._learn_from_text(view, mind, host.id, f"I'm voting for {agent.name}, they're suspicious", 2, 1.0, False)
    assert mind.open_accusations  # a real accusation still registers


def test_no_opening_reaction_and_calm_personalities_do_not_laugh():
    from app.phrases import REACTION_POOLS

    for key in ("analytical", "strategic", "quiet"):
        assert not any(e in line for line in REACTION_POOLS[key] for e in ("😂", "🤣", "lol", "LOL"))
    g, clock, host = day_game()
    ai = AIOrchestrator(g, seed=7)
    for p in g.players.values():
        if p.is_human:
            continue
        view = g.agent_view(p.id)
        mind = ai._mind(p.id)
        for _ in range(30):  # nobody has spoken yet
            intent, _ctx = ai._pick_spontaneous(view, mind)
            assert intent != "reaction"
    analytical = next((p for p in g.players.values() if not p.is_human and ai._persona(p.id).key == "analytical"), None)
    if analytical:
        view = g.agent_view(analytical.id)
        mind = ai._mind(analytical.id)
        assert ai.compose(view, mind, "reaction", {}) in REACTION_POOLS["analytical"]


def test_ai_still_never_reads_foreign_roles_after_tuning():
    import inspect
    import app.ai as ai_mod

    src = inspect.getsource(ai_mod)
    assert not re.search(r"players\[[^\]]*\]\.role", src)
