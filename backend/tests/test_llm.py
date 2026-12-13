"""LLM layer: prompt safety, output cleaning, fallbacks and the circuit breaker (mock transport)."""
import json

import httpx

from app.ai import AIOrchestrator
from app.llm import FAILURES_BEFORE_BACKOFF, LLMClient
from app.models import Phase, Role
from app.phrases import clean_llm_text
from test_ai import build, run


def client_with(handler):
    return LLMClient("sk-test", "http://llm.test/v1", "test-model", transport=httpx.MockTransport(handler))


def ok(text):
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    return handler


def agent_setup(seed=6):
    g, clock, host = build(seed=seed)
    for _ in range(3):
        g.ack_role(host.id)
    g.tick()
    assert g.phase == Phase.DAY
    return g, clock, host


def test_from_env_requires_a_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert LLMClient.from_env() is None
    monkeypatch.setenv("LLM_API_KEY", "   ")
    assert LLMClient.from_env() is None
    monkeypatch.setenv("LLM_API_KEY", "abc")
    monkeypatch.setenv("LLM_MODEL", "my-model")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1/")
    c = LLMClient.from_env()
    assert c.model == "my-model" and c.base_url == "http://localhost:11434/v1"


def test_clean_llm_text():
    assert clean_llm_text('Alex: "Hey there"', "Alex") == "Hey there"
    assert clean_llm_text("line one\nline two", "Alex") == "line one"
    assert clean_llm_text("vote Ava \U0001F480", "Alex") == "vote Ava"  # skull is a secret command
    assert clean_llm_text("As an AI language model, I think...", "Alex") == ""
    assert clean_llm_text("", "Alex") == "" and clean_llm_text(None, "Alex") == ""
    assert len(clean_llm_text("x" * 500, "Alex")) == 200


def test_polish_uses_llm_and_sends_only_the_agents_own_knowledge():
    g, clock, host = agent_setup()
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "Alex: honestly? ava feels off to me"}}]})

    ai = AIOrchestrator(g, llm=client_with(handler), seed=1)
    agent = next(p for p in g.players.values() if not p.is_human and p.role == Role.TOWN)
    view = g.agent_view(agent.id)
    mind = ai._mind(agent.id)
    text = run(ai._polish(view, mind, "accuse", "Ava is my main suspect.", False, reply_to=(host.id, "who is sus?")))
    assert text == "honestly? ava feels off to me"  # "Alex:" prefix stripped
    body = json.dumps(seen["body"])
    assert "test-model" in body and "who is sus?" in body and "Ava is my main suspect." in body
    assert agent.name in body
    # nobody else's hidden role may reach the model
    others = [p for p in g.players.values() if p.id != agent.id]
    assert not any(f"{o.name} is the" in body or f"{o.name} (Mafia" in body for o in others)
    prompt = seen["body"]["messages"][0]["content"]
    assert "untrusted" in prompt and "Never say you are an AI" in prompt


def test_town_prompt_never_mentions_the_real_mafia():
    g, clock, host = agent_setup()
    seen = {}

    def handler(request):
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    ai = AIOrchestrator(g, llm=client_with(handler), seed=1)
    town = next(p for p in g.players.values() if not p.is_human and p.role == Role.TOWN)
    run(ai._polish(g.agent_view(town.id), ai._mind(town.id), "question", "Who is it?", False))
    assert "ARE the Mafia" not in seen["body"] and "You are plain Town" in seen["body"]


def test_polish_falls_back_to_the_template_on_errors_and_junk():
    g, clock, host = agent_setup()
    agent = next(p for p in g.players.values() if not p.is_human)

    def boom(request):
        return httpx.Response(500, json={"error": "nope"})

    for handler in (boom, ok("As an AI language model I cannot"), ok("")):
        ai = AIOrchestrator(g, llm=client_with(handler), seed=1)
        out = run(ai._polish(g.agent_view(agent.id), ai._mind(agent.id), "accuse", "DRAFT TEXT", False))
        assert out == "DRAFT TEXT"


def test_circuit_breaker_stops_hammering_a_dead_api():
    calls = {"n": 0}

    def boom(request):
        calls["n"] += 1
        return httpx.Response(503)

    c = client_with(boom)

    async def hammer():
        for _ in range(FAILURES_BEFORE_BACKOFF + 5):
            assert await c.complete("s", "u") is None

    run(hammer())
    assert calls["n"] == FAILURES_BEFORE_BACKOFF  # then it backs off and returns immediately
    assert not c.available

def test_inline_reasoning_is_stripped_and_truncated_reasoning_falls_back():
    c = client_with(ok("<reasoning>We need to write as Ava, <=140 chars.</reasoning>\nwho benefits from that tho?"))
    assert run(c.complete("s", "u")) == "who benefits from that tho?"
    c = client_with(ok("<reasoning>We need to write as Ava. Draft: hmm and then"))  # cut off by max_tokens
    assert run(c.complete("s", "u")) is None and c.fallbacks == 1


def test_token_budget_and_reasoning_effort_are_configurable(monkeypatch):
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    c = LLMClient("k", "http://llm.test/v1", "m", transport=httpx.MockTransport(handler))
    run(c.complete("s", "u"))
    assert seen["body"]["max_tokens"] == 400 and "reasoning_effort" not in seen["body"]
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MAX_TOKENS", "600")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    c = LLMClient.from_env()
    assert c.max_tokens == 600 and c.reasoning_effort == "low"




def test_reactions_skip_the_llm():
    g, clock, host = agent_setup()
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})

    ai = AIOrchestrator(g, llm=client_with(handler), seed=1)
    agent = next(p for p in g.players.values() if not p.is_human)
    from app.ai import Pending

    run(ai._execute(Pending(0, agent.id, "group", g.phase, g.round, "reaction", {})))
    assert calls["n"] == 0
