# Mafia AI

A multiplayer browser game of social deduction. Ten players (1–10 humans, the rest AI agents) sit in a
texting-style town. One is the **Mafia**, one the **Detective**, one the **Doctor**, and seven are **Town**.
Nobody knows who is human and who is an AI until the Results screen.

Built from `ai_famia_game.docx`. The look and feel follow the "Midnight City" prototype
(https://questmates-room-rally.lovable.app/).

## Run it

Requirements: Python 3.11+, Node 20+.

```bash
# 1. backend
cd backend
pip install -r requirements.txt
# 2. frontend (production build, served by the backend)
cd ../frontend
npm install
npm run build
# 3. start everything on http://localhost:8000
cd ../backend
python run.py   # uses the same Python for pip and the server; installs anything missing
```

Open http://localhost:8000, choose **Create a game**, and press **Invite AI agents** then
**Start the mystery**. Share the `MAF-xxxxxx` code (or the invite link, `/?join=MAF-xxxxxx`) with friends.

Frontend development with hot reload: run the backend as above, then `npm run dev` in `frontend/`
(port 5173, proxies `/api` and `/ws` to port 8000; override with `BACKEND_URL`).

### Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `MAFIA_DAY_SECONDS` | 180 | Day discussion length |
| `MAFIA_VOTE_SECONDS` | 60 | Voting length |
| `MAFIA_NIGHT_SECONDS` | 60 | Night length |
| `MAFIA_NIGHT_MIN_SECONDS` | 8 | Earliest the night can end once all actions are in |
| `MAFIA_ROLE_REVEAL_SECONDS` | 25 | Role reveal screen length |
| `MAFIA_AI_PACE` | 1.0 | Multiplier on AI reaction delays (lower is faster) |
| `LLM_API_KEY` | unset | Enables the optional LLM wording layer |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI-compatible endpoint |
| `LLM_MODEL` | `gpt-4o-mini` | Model name |

Without `LLM_API_KEY` the AI runs entirely on its rules engine and phrase templates.

### Troubleshooting

* **Screen flickers after "Start", then returns to the home screen; the server log says
  `No supported WebSocket library detected`.** Your Python environment has uvicorn without a WebSocket
  backend. Start the server with `python run.py` from `backend/` instead of a bare `uvicorn` command. It
  installs anything missing into the *same* Python that runs the server. The usual cause is that `pip` and
  `uvicorn` belong to different Python installs (check with `where pip` / `where uvicorn`).
  Alternatively: `python -m pip install -r requirements.txt` then `python -m uvicorn app.main:app --port 8000`.
* **`POST /api/games/XXX/join 400`** just means the game code does not exist, was mistyped, or the game has
  already started. Codes look like `MAF-123456`.
* Games live in memory, so restarting the server ends all games.

### Tests

```bash
cd backend && python -m pytest -q     # engine, AI and API tests
cd frontend && npm run build          # type-check + bundle
```

## How to play

* **Day** (180s): talk in the Town square or whisper privately. When every living human presses
  *I'm ready to vote*, voting starts early.
* **Voting** (60s): one vote each. Most votes is eliminated. A tie means nobody is eliminated.
* **Night** (60s): the town square is closed, private chats stay open.
  * Mafia: pick a target, or open a private chat and send just 💀. The skull is never delivered and the
    target is not notified. You see "Kill request submitted for X". Outside night, 💀 is a normal message.
  * Doctor: protect one player. Detective: investigate one player (results go in your notebook).
* **Morning**: either "X was killed" or "Someone was attacked, but the Doctor saved them!"
* **Winning**: Town wins when the Mafia is eliminated. Mafia wins when living Town ≤ living Mafia.
* Eliminated players can spectate only. Roles and human/AI identities are revealed on the Results screen.
* Refreshing or reconnecting restores your seat using the Game ID plus a private token stored in the browser.

## Architecture

```
backend/app
  models.py    enums, Player, Message, Timings, GameError
  engine.py    Game: server-authoritative rules, phases, night resolution, win checks,
               view_for() (per-player filtered state) and agent_view() (AI-safe state)
  ai.py        AIOrchestrator: per-agent memory, personalities, vote/night decisions,
               DM replies, AI-initiated DMs, phrase templates
  llm.py       optional OpenAI-compatible paraphrase client
  manager.py   Room (game loop, AI loop, WebSocket broadcast) and GameManager
  main.py      FastAPI: REST (create/join/info), /ws/{game_id}?pid=&token=, serves frontend/dist
frontend/src
  screens/     Welcome, Lobby, RoleReveal, GameRoom, Results
  useGame.ts   WebSocket hook, auto-reconnect, session persistence
```

Design decisions:

* **Server authoritative.** The client only sends intents (chat, DM, vote, night action, ready). The engine
  validates phase, aliveness and roles, and rejects illegal actions.
* **Hidden information.** Every broadcast is built per player by `view_for`; other players' roles and
  human/AI flags are not in the payload until the game ends. AI agents receive an `AgentView` that contains
  only what that seat could legitimately know (own role, own Detective results, public chat, DMs it is part of).
* **Hybrid AI.** Rules decide *what* to do (who to suspect, vote or save); templates, or optionally an LLM,
  decide *how it is phrased*. The LLM never sees hidden state and cannot change a decision.
* **State is in memory.** A game lives in the server process. The spec's PostgreSQL persistence is a natural
  next step: `Game` is a plain data object that can be serialized per event.
* **Choices where the spec was open:** private chat stays open day and night; the group chat is closed at
  night; if all humans are eliminated the game continues at a faster spectator pace; votes are shown after
  each round on the "Last vote" board.

