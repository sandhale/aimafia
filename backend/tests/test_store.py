"""Persistence: snapshot round-trip, database store, restart recovery, summary API.

Runs against SQLite by default. Set TEST_DATABASE_URL (e.g. a PostgreSQL URL) to run the same
tests against a real PostgreSQL server as well.
"""
import asyncio
import json
import os
import random

import pytest
from fastapi.testclient import TestClient

from app import main
from app.ai import AIOrchestrator
from app.engine import Game
from app.manager import GameManager
from app.models import Phase, Role, Timings
from app.store import SqlStore, Store, make_store, normalize_url
from test_ai import build, run
from test_engine import FakeClock

URLS = ["sqlite"]
if os.getenv("TEST_DATABASE_URL"):
    URLS.append("external")


@pytest.fixture(params=URLS)
def store(request, tmp_path):
    if request.param == "sqlite":
        s = SqlStore(f"sqlite:///{tmp_path / 'mafia.db'}")
    else:
        s = SqlStore(os.environ["TEST_DATABASE_URL"])
    s.init()
    if request.param == "external":  # start from a clean slate on a shared server
        with s.engine.begin() as c:
            for table in ("game_events", "messages", "players", "games"):
                c.exec_driver_sql(f"DELETE FROM {table}")
    yield s
    s.close()


def play(g, clock, ai, seconds):
    async def drive():
        for _ in range(int(seconds / 0.5)):
            clock.advance(0.5)
            g.tick()
            await ai.step()
            if g.phase == Phase.ROLE_REVEAL:
                for h in g.humans():
                    g.ack_role(h.id)

    run(drive())


def mid_game(seed=5, seconds=150):
    g, clock, host = build(seed=seed)
    ai = AIOrchestrator(g, seed=seed)
    play(g, clock, ai, seconds)
    return g, clock, host, ai


def test_normalize_url():
    assert normalize_url("postgres://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    assert normalize_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"


def test_snapshot_roundtrip_preserves_everything():
    g, clock, host, _ = mid_game()
    assert g.round >= 1 and len(g.messages) > 5 and g.events
    snap = json.loads(json.dumps(g.to_snapshot()))  # must be JSON-safe
    h = Game.from_snapshot(snap, clock=FakeClock())
    assert h.phase == g.phase and h.round == g.round and h.host_id == g.host_id
    assert [(p.id, p.name, p.role, p.alive, p.personality, p.token) for p in h.players.values()] == [
        (p.id, p.name, p.role, p.alive, p.personality, p.token) for p in g.players.values()
    ]
    assert [(m.id, m.text, m.channel, m.author_id) for m in h.messages] == [(m.id, m.text, m.channel, m.author_id) for m in g.messages]
    assert h.votes == g.votes and h.deaths == g.deaths and h.events == g.events
    assert not any(p.connected for p in h.players.values())
    # a restored game is fully playable: the next message gets a fresh, unique id
    msg = h._system("hello")
    assert msg.id == g._msg_seq + 1


def test_snapshot_keeps_secrets_server_side_only():
    g, *_ = mid_game()
    me = g.humans()[0].id
    view = json.dumps(g.view_for(me))
    assert "night_action" not in view and '"events"' not in view
    assert g.humans()[0].token not in view


def test_restored_timers_get_a_grace_period():
    g, clock, *_ = mid_game()
    snap = g.to_snapshot()
    snap["remaining"] = 0.5  # was about to expire when the server stopped
    h = Game.from_snapshot(snap, clock=FakeClock())
    assert h.deadline - h.clock() >= 20


def test_store_saves_incrementally_without_duplicates(store):
    g, clock, host, ai = mid_game(seconds=60)
    store.save(g.to_snapshot())
    first = store.summary(g.id)
    play(g, clock, ai, 90)
    store.save(g.to_snapshot())
    store.save(g.to_snapshot())  # idempotent
    s = store.summary(g.id)
    assert s["messages"] == len(g.messages) > first["messages"]
    assert s["events"] == len(g.events) > first["events"]
    assert store.exists(g.id) and not store.exists("MAF-999999")


def test_summary_hides_roles_until_the_game_ends(store):
    g, clock, host, ai = mid_game(seconds=30)
    store.save(g.to_snapshot())
    assert "players" not in store.summary(g.id)
    # finish the game quickly
    for p in g.alive_players():
        if p.role != Role.MAFIA:
            g._eliminate(p, "vote")
            if g._check_win():
                break
    assert g.phase == Phase.ENDED
    store.save(g.to_snapshot())
    s = store.summary(g.id)
    assert s["winner"] in ("town", "mafia") and s["endedAt"]
    assert {p["role"] for p in s["players"]} >= {"mafia"}
    assert sum(1 for p in s["players"] if p["isHuman"]) == 1


def test_load_recent_respects_age(store):
    g, *_ = mid_game(seconds=10)
    store.save(g.to_snapshot())
    assert [s["id"] for s in store.load_recent(3600)] == [g.id]
    assert store.load_recent(-10) == []


def test_bad_database_url_falls_back_to_memory():
    s = make_store("postgresql://nobody:x@127.0.0.1:1/none")
    assert isinstance(s, Store) and not s.enabled
    assert not make_store(None).enabled


def test_manager_restores_a_running_game_after_restart(store):
    async def scenario():
        timings = Timings(role_reveal=2, day=30, vote=10, night=10, night_min=1)
        m1 = GameManager(timings=timings, pace=0.05, store=store)
        room, host = m1.create("Sandip")
        room.game.fill_with_ai(host.id)
        room.game.start(host.id)
        await asyncio.sleep(2.5)  # past role reveal, into day 1 with AI chatter
        await room.persist(force=True)
        saved = room.game
        await m1.shutdown()

        m2 = GameManager(timings=timings, pace=0.05, store=SqlStore(store.url))
        assert await m2.restore() == 1
        back = m2.get(saved.id)
        assert back is not None and back.game is not saved
        assert back.game.players[host.id].token == host.token  # same player can reconnect
        assert back.game.phase == saved.phase and back.game.round == saved.round
        assert len(back.game.messages) >= len(saved.messages)
        # every restored message counts as already answered, so agents don't reply to old chat
        for mind in back.ai.minds.values():
            assert {m.id for m in back.game.messages if m.channel == "group"} <= mind.replied_to
        before = len(back.game.messages)
        await asyncio.sleep(1.5)
        assert back.game.phase in (Phase.DAY, Phase.VOTING, Phase.NIGHT)
        assert back.game.version >= 1 and len(back.game.messages) >= before
        await m2.shutdown()

    asyncio.new_event_loop().run_until_complete(scenario())


def test_stopped_game_is_removed_and_not_restored(store):
    async def scenario():
        m1 = GameManager(timings=Timings(role_reveal=2, day=30, vote=10, night=10, night_min=1), pace=0.05, store=store)
        room, host = m1.create("Sandip")
        await room.persist(force=True)
        assert store.exists(room.game.id)
        gid = room.game.id
        await room.handle(host.id, {"type": "stop"})
        assert m1.get(gid) is None and not store.exists(gid)
        await m1.shutdown()
        m2 = GameManager(timings=m1.timings, pace=0.05, store=SqlStore(store.url))
        assert await m2.restore() == 0
        await m2.shutdown()

    asyncio.new_event_loop().run_until_complete(scenario())



def test_game_ids_stay_unique_across_restarts(store):
    g, *_ = mid_game(seconds=5)
    store.save(g.to_snapshot())
    mgr = GameManager(store=store)

    class Rigged(random.Random):
        calls = 0

        def randint(self, a, b):  # first draw collides with the saved game, then a free one
            Rigged.calls += 1
            return int(g.id[-6:]) if Rigged.calls == 1 else 123456

    mgr._rng = Rigged()
    assert mgr._new_id() == "MAF-123456"


def test_summary_endpoint_and_health(store):
    g, *_ = mid_game(seconds=5)
    store.save(g.to_snapshot())
    main.manager = GameManager(store=store)
    with TestClient(main.app) as c:
        assert c.get("/api/health").json()["database"] == store.kind
        r = c.get(f"/api/games/{g.id.lower()}/summary")
        assert r.status_code == 200 and r.json()["gameId"] == g.id and "players" not in r.json()
        assert c.get("/api/games/MAF-000000/summary").status_code == 404



def test_game_counter_survives_delete_and_backfills(store):
    g, *_ = mid_game(seconds=5)
    store.save(g.to_snapshot())  # saved before the counter existed
    store.init()  # backfills
    assert store.game_count() == 1
    store.record_game("MAF-111111")
    store.record_game("MAF-111111")  # idempotent
    assert store.game_count() == 2
    store.delete(g.id)  # a stopped game still counts
    assert store.game_count() == 2


def test_summary_without_database_is_404():
    main.manager = GameManager()
    with TestClient(main.app) as c:
        assert c.get("/api/health").json()["database"] == "memory"
        assert c.get("/api/games/MAF-123456/summary").status_code == 404
