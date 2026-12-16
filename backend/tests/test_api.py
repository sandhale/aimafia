"""End-to-end API + WebSocket test using Starlette's TestClient."""
import pytest
from fastapi.testclient import TestClient

from app import main
from app.manager import GameManager
from app.models import Timings


@pytest.fixture()
def client():
    main.manager = GameManager(timings=Timings(role_reveal=2, day=5, vote=3, night=3, night_min=1), pace=0.05)
    with TestClient(main.app) as c:
        yield c


def drain_until(ws, pred, limit=200):
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == "state" and pred(msg["state"]):
            return msg["state"]
        if msg["type"] == "error":
            raise AssertionError(msg["message"])
    raise AssertionError("condition never met")


def test_create_join_and_validation(client):
    r = client.post("/api/games", json={"name": "Sandip"})
    assert r.status_code == 200
    s = r.json()
    assert s["gameId"].startswith("MAF-") and len(s["gameId"]) == 10
    assert client.get(f"/api/games/{s['gameId']}").json()["open"] is True
    assert client.post(f"/api/games/{s['gameId']}/join", json={"name": "Sandip"}).status_code == 400
    assert client.post("/api/games/MAF-000000/join", json={"name": "Rahul"}).status_code == 400
    j = client.post(f"/api/games/{s['gameId'].lower()}/join", json={"name": "Rahul"})
    assert j.status_code == 200


def test_game_counter_counts_unique_games(client):
    assert client.get("/api/stats").json() == {"games": 0}
    client.post("/api/games", json={"name": "Sandip"})
    s = client.post("/api/games", json={"name": "Rahul"}).json()
    client.post(f"/api/games/{s['gameId']}/join", json={"name": "Asha"})  # joining is not a new game
    assert client.get("/api/stats").json() == {"games": 2}


def test_ws_rejects_bad_token(client):
    s = client.post("/api/games", json={"name": "Sandip"}).json()
    with pytest.raises(Exception):
        with client.websocket_connect(f"/ws/{s['gameId']}?pid={s['playerId']}&token=nope"):
            pass


def test_full_flow_over_websocket(client):
    s = client.post("/api/games", json={"name": "Sandip"}).json()
    j = client.post(f"/api/games/{s['gameId']}/join", json={"name": "Rahul"}).json()
    with client.websocket_connect(f"/ws/{s['gameId']}?pid={s['playerId']}&token={s['token']}") as host, \
            client.websocket_connect(f"/ws/{s['gameId']}?pid={j['playerId']}&token={j['token']}") as friend:
        st = drain_until(host, lambda x: x["phase"] == "lobby")
        assert {p["type"] for p in st["players"]} == {"human"}

        # non-host cannot invite AI
        friend.send_json({"type": "invite_ai"})
        while True:
            m = friend.receive_json()
            if m["type"] == "error":
                assert "host" in m["message"].lower()
                break

        host.send_json({"type": "invite_ai"})
        st = drain_until(host, lambda x: len(x["players"]) == 10)
        assert sum(1 for p in st["players"] if p["type"] == "ai") == 8
        host.send_json({"type": "start"})
        st = drain_until(host, lambda x: x["phase"] == "role_reveal")
        assert st["you"]["role"] in ("mafia", "detective", "doctor", "town")
        # nobody else's role/type is exposed once started
        assert all("role" not in p and "type" not in p for p in st["players"])

        host.send_json({"type": "ack_role"})
        friend.send_json({"type": "ack_role"})
        st = drain_until(host, lambda x: x["phase"] == "day")
        host.send_json({"type": "chat", "text": "Who do you think is Mafia? 🤔"})
        st = drain_until(friend, lambda x: any(m["text"].startswith("Who do you think") for m in x["group"]))
        assert st["phase"] in ("day", "voting")
        # the game keeps moving on its own timers into voting
        drain_until(host, lambda x: x["phase"] in ("voting", "night"))


def test_reconnect_keeps_role(client):
    s = client.post("/api/games", json={"name": "Sandip"}).json()
    url = f"/ws/{s['gameId']}?pid={s['playerId']}&token={s['token']}"
    with client.websocket_connect(url) as ws:
        ws.send_json({"type": "invite_ai"})
        drain_until(ws, lambda x: len(x["players"]) == 10)
        ws.send_json({"type": "start"})
        role = drain_until(ws, lambda x: x["phase"] == "role_reveal")["you"]["role"]
    with client.websocket_connect(url) as ws:
        st = drain_until(ws, lambda x: x["phase"] != "lobby")
        assert st["you"]["role"] == role


def test_host_can_stop_the_game_anytime(client):
    s = client.post("/api/games", json={"name": "Sandip"}).json()
    j = client.post(f"/api/games/{s['gameId']}/join", json={"name": "Rahul"}).json()
    with client.websocket_connect(f"/ws/{s['gameId']}?pid={s['playerId']}&token={s['token']}") as host, \
            client.websocket_connect(f"/ws/{s['gameId']}?pid={j['playerId']}&token={j['token']}") as friend:
        drain_until(host, lambda x: x["phase"] == "lobby")
        host.send_json({"type": "invite_ai"})
        drain_until(host, lambda x: len(x["players"]) == 10)
        host.send_json({"type": "start"})
        drain_until(host, lambda x: x["phase"] == "role_reveal")

        # a non-host cannot stop it
        friend.send_json({"type": "stop"})
        while True:
            m = friend.receive_json()
            if m["type"] == "error":
                assert "host" in m["message"].lower()
                break
        assert client.get(f"/api/games/{s['gameId']}").status_code == 200

        # the host can, mid-game; everyone is told
        host.send_json({"type": "stop"})
        for ws in (host, friend):
            while True:
                m = ws.receive_json()
                if m["type"] == "stopped":
                    assert "host" in m["message"].lower()
                    break
    assert client.get(f"/api/games/{s['gameId']}").status_code == 404
    assert client.post(f"/api/games/{s['gameId']}/join", json={"name": "Late"}).status_code == 400

