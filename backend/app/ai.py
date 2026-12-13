"""AI agent orchestration for Mafia AI.

Design (spec sections 5 and 8):
* One orchestrator per game controls every AI agent, but each agent keeps its
  own private :class:`Mind` (memory, suspicion, alliances, claims).
* Agents only ever see an :class:`~app.engine.AgentView`, which contains their
  own role and nothing about anyone else's hidden role.
* Hybrid intelligence: rules decide *what* to do (vote / kill / protect /
  investigate / which intent to speak on); an optional LLM only *words* the
  chat line. Without an LLM, personality-flavoured templates are used.
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Optional

from .engine import AgentView, Game
from .llm import LLMClient
from .models import GameError, Phase, Role

log = logging.getLogger("mafia.ai")


# --------------------------------------------------------------------------- personalities
@dataclass(frozen=True)
class Personality:
    key: str
    label: str
    behavior: str
    talk: float  # how chatty (0-1)
    aggression: float  # how readily it accuses
    emoji: float  # chance of adding an emoji
    noise: float  # decision randomness


PERSONALITIES = {
    "aggressive": Personality("aggressive", "Aggressive", "Frequently accuses others", 0.85, 0.9, 0.4, 0.1),
    "analytical": Personality("analytical", "Analytical", "Looks for contradictions", 0.6, 0.45, 0.15, 0.05),
    "defensive": Personality("defensive", "Defensive", "Challenges accusations", 0.6, 0.3, 0.3, 0.1),
    "quiet": Personality("quiet", "Quiet", "Observes conversations", 0.3, 0.25, 0.2, 0.1),
    "persuasive": Personality("persuasive", "Persuasive", "Influences group decisions", 0.7, 0.5, 0.35, 0.1),
    "reactive": Personality("reactive", "Reactive", "Responds strongly", 0.75, 0.6, 0.6, 0.15),
    "strategic": Personality("strategic", "Strategic", "Builds alliances", 0.55, 0.5, 0.2, 0.05),
    "skeptical": Personality("skeptical", "Skeptical", "Questions everyone's motives", 0.65, 0.55, 0.25, 0.1),
    "unpredictable": Personality("unpredictable", "Unpredictable", "Occasionally changes opinions", 0.6, 0.5, 0.5, 0.6),
}

EMOJIS = ["🤔", "👀", "😅", "😬", "🕵️", "🔥", "😏", "🙃", "🧐"]
REACTIONS = ["👀", "😂", "🤔", "😬", "🔥", "🙌", "😅", "lol", "hmm...", "wow", "true", "fair"]
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")

# --------------------------------------------------------------------------- phrase library
T: dict[str, list[str]] = {
    "accuse": [
        "I don't love how {t} has been acting. Something's off.",
        "{t} is my main suspect right now.",
        "Anyone else getting Mafia vibes from {t}?",
        "Be honest, {t}. What are you hiding?",
        "I'd keep a close eye on {t} today.",
    ],
    "defend": [
        "Me? {p}, that's a stretch. I'm not the Mafia!",
        "{p}, accusing me without evidence doesn't help the town.",
        "Easy, {p}. If I were Mafia I'd be a lot quieter.",
        "That's exactly what the Mafia would say, {p}. Why target me?",
        "I'm Town. {p}, why the rush to point at me?",
    ],
    "reply": [
        "Good question, {p}. I'm still watching everyone.",
        "I hear you, {p}. Who's your top suspect?",
        "Fair point, {p}. I'm not sure yet.",
        "Thanks for asking, {p}. Honestly I'm leaning toward {t}.",
    ],
    "agree": [
        "I agree with {p} about {t}. The pieces fit.",
        "{p} might be onto something with {t}.",
        "Same feeling about {t} here, {p}.",
    ],
    "question": [
        "{t}, you've been quiet. What's your read on things?",
        "Who do you all think is Mafia? I'm still unsure.",
        "{t}, who would you vote for right now?",
        "Does anyone have actual evidence, or are we all guessing?",
    ],
    "silent": [
        "{t} hasn't said a word. Suspicious silence?",
        "Anyone else notice {t} is barely talking?",
    ],
    "hurry": [
        "Let's not run out the clock. We need a name to vote for. ⏳",
        "Time's ticking. Who are we going with?",
    ],
    "announce_vote": [
        "I'm voting for {t}. Fight me. 🗳️",
        "My vote goes to {t} this round.",
        "Voting {t}. Hope I'm right! 🤞",
    ],
    "mourn": [
        "Poor {t}... 😢 The Mafia is definitely among us.",
        "Rest in peace, {t}. We have to find who did this.",
        "{t} is gone. We can't waste this vote.",
    ],
    "relief": [
        "No one died? The Doctor must have saved someone! 🩺",
        "A quiet morning... the Mafia missed. Let's use it well.",
    ],
    "claim_mafia": [
        "I'm the Detective and I investigated {t}. They are the Mafia! Vote them out! 🕵️",
        "Detective here. {t} came back as Mafia. Trust me, vote {t}.",
    ],
    "dm_open": [
        "Hey {p}, I trust you more than most here. Want to team up? 🤝",
        "Psst - who's your top suspect? Mine's {t}.",
        "I think {t} is dangerous. Are you with me on this?",
        "Let's keep each other posted. I'll vote with you if you vote with me.",
    ],
    "dm_accept": ["Deal. I've got your back. 🤝", "Alright, I'm in. Let's vote together.", "Works for me. Keep me posted!"],
    "dm_decline": [
        "I'm not sure I can trust anyone yet. Let's see how the vote goes.",
        "Maybe later. I need more info first.",
    ],
    "dm_agree": ["Funny, I've been thinking the same about {t}.", "Yes! I was just about to say {t} is acting weird."],
    "dm_doubt": ["Hmm, {t}? I don't see it yet. What makes you say that?", "Not convinced about {t}. Any proof?"],
    "dm_accused": ["Me? No way. I'm Town. Why would you think that?", "Wow, okay. I'm not the Mafia. Where is this coming from?"],
    "dm_lean": ["I'm leaning towards {t}, but not locked in. You?", "Honestly? {t}. But I could be wrong."],
    "dm_default": ["Interesting. Keep talking, I'm listening.", "Noted. I'll keep that in mind.", "Hmm, tell me more."],
}

# personality-specific lines (added on top of the generic pool for selected intents)
P: dict[str, dict[str, list[str]]] = {
    "aggressive": {
        "accuse": ["Let's stop dancing around it. {t} is Mafia and I'm not afraid to say it! 😤", "{t}, you've been way too smooth. Explain yourself!"],
        "defend": ["Come at me all you want, {p}. I'm not Mafia and you know it!"],
    },
    "analytical": {
        "accuse": ["Looking at who said what, {t}'s story has gaps. That's a red flag.", "{t} changed their tune after the last round. That's a contradiction."],
        "defend": ["Check the record, {p}: nothing I've said is inconsistent. Can you say the same?"],
    },
    "skeptical": {
        "accuse": ["Why is nobody questioning {t}? Seems too convenient. 🧐"],
        "defend": ["Why are you so quick to accuse me, {p}? That itself is suspicious."],
    },
    "persuasive": {
        "accuse": ["Friends, think about it: {t} benefits most from the confusion. Let's talk about it."],
        "defend": ["Let's stay calm, {p}. Burning an innocent hurts all of us - including you."],
    },
    "reactive": {
        "accuse": ["WAIT. {t}?! That's so sketchy! 😳"],
        "defend": ["WHAT?! Me?! {p}, no way! 😤"],
    },
    "strategic": {"accuse": ["If we narrow it down, {t} fits the Mafia profile best. Let's coordinate."]},
    "unpredictable": {"accuse": ["Hot take: {t}. Don't ask me why yet. 😏"]},
    "quiet": {"accuse": ["...I've been watching. {t} feels off."]},
    "defensive": {
        "defend": ["I knew someone would blame me. {p}, what's your proof?"],
        "accuse": ["I'm not accusing lightly, but {t} makes me nervous."],
    },
}

ACCUSE_RE = re.compile(
    r"\b(sus|suspicious|suspect|mafia|fishy|shady|lying|liar|guilty|don'?t trust|acting weird|off|sketchy|vote)\b",
    re.I,
)
DEFEND_RE = re.compile(r"\b(innocent|vouch|i trust|not mafia|not sus|is town|is fine|cleared)\b", re.I)
SELF_DEFEND_RE = re.compile(r"\b(i'?m (not|town)|i am (not|town)|not the mafia)\b", re.I)
CLAIM_RE = re.compile(r"\b(i'?m|i am|im) (the )?(detective|doctor)\b", re.I)
ALLY_RE = re.compile(r"\b(team up|alliance|ally|together|partner|work with|got your back|with me)\b", re.I)


# --------------------------------------------------------------------------- mind
@dataclass
class Mind:
    """Private memory of a single AI agent."""

    rng: random.Random
    suspicion: dict = field(default_factory=lambda: defaultdict(float))
    accusers: dict = field(default_factory=lambda: defaultdict(set))  # target -> {accusers}
    spoke: Counter = field(default_factory=Counter)
    claims: dict = field(default_factory=dict)  # player -> claimed role
    allies: set = field(default_factory=set)
    known_mafia: set = field(default_factory=set)
    known_innocent: set = field(default_factory=set)
    open_accusations: list = field(default_factory=list)  # (msg_id, accuser) aimed at me
    seen_group: int = 0
    seen_dm: int = 0
    seen_votes: set = field(default_factory=set)
    round_seen: int = -1
    next_speak: float = 0.0
    dm_at: Optional[float] = None
    dm_target: Optional[str] = None
    first_spoke: bool = False
    announced_claims: set = field(default_factory=set)
    last_protected: Optional[str] = None
    recent_texts: list = field(default_factory=list)
    replied_to: set = field(default_factory=set)
    vote_announced_round: int = -1


@dataclass
class Pending:
    due: float
    agent: str
    kind: str  # group | dm | vote | night
    phase: Phase
    round: int
    intent: str = ""
    ctx: dict = field(default_factory=dict)


class AIOrchestrator:
    def __init__(self, game: Game, llm: Optional[LLMClient] = None, pace: float = 1.0, seed: Optional[int] = None):
        self.game = game
        self.llm = llm
        self.pace = pace
        self.rng = random.Random(seed)
        self.minds: dict[str, Mind] = {}
        self.pending: list[Pending] = []

    # ------------------------------------------------------------ helpers
    def _agents(self):
        return [p for p in self.game.players.values() if not p.is_human and p.alive and p.role is not None]

    def _mind(self, pid: str) -> Mind:
        m = self.minds.get(pid)
        if m is None:
            m = self.minds[pid] = Mind(rng=random.Random(self.rng.random()))
        return m

    def _persona(self, pid: str) -> Personality:
        return PERSONALITIES[self.game.players[pid].personality or "analytical"]

    def _has_pending(self, pid: str, kinds: tuple) -> bool:
        return any(p.agent == pid and p.kind in kinds for p in self.pending)

    @staticmethod
    def _names(view: AgentView) -> dict:
        return {p["id"]: p["name"] for p in view.players}

    @staticmethod
    def _alive_ids(view: AgentView) -> set:
        return {p["id"] for p in view.players if p["alive"]}

    def _alive_others(self, view: AgentView) -> list:
        return [p["id"] for p in view.players if p["alive"] and p["id"] != view.me]

    def _pace(self, lo: float, hi: float, mind: Mind) -> float:
        return mind.rng.uniform(lo, hi) * self.pace

    @staticmethod
    def _chat_volume(mind: Mind) -> int:
        """How many group messages this agent has seen from others (silence needs context)."""
        return sum(mind.spoke.values())

    # ------------------------------------------------------------ observation
    @staticmethod
    def _mentions(view: AgentView, text: str, exclude: tuple = ()) -> list:
        return [
            p["id"]
            for p in view.players
            if p["id"] not in exclude and re.search(r"\b" + re.escape(p["name"]) + r"\b", text, re.I)
        ]

    def _learn_from_text(self, view: AgentView, mind: Mind, author: str, text: str, msg_id: int, weight: float, private: bool) -> None:
        low = text.lower()
        mentioned = self._mentions(view, text, exclude=(author,))
        trust = 0.5 if mind.suspicion[author] > 1.0 else 1.0
        if author in mind.allies:
            trust = 1.2
        claim = CLAIM_RE.search(low)
        if claim:
            mind.claims[author] = claim.group(3).lower()
            if view.role != Role.MAFIA:
                mind.suspicion[author] -= 0.15  # tentative trust in claimed power roles
        defend_hit = DEFEND_RE.search(low) and not re.search(r"don'?t trust", low)
        if mentioned and defend_hit:
            for t in mentioned[:2]:
                mind.suspicion[t] -= 0.3 * trust * weight
        elif mentioned and ACCUSE_RE.search(low):
            for t in mentioned[:2]:
                if author in mind.accusers[t]:
                    continue
                mind.accusers[t].add(author)
                mind.suspicion[t] += 0.55 * trust * weight
                if t == view.me:
                    mind.open_accusations.append((msg_id, author))
                    if author not in mind.allies:
                        mind.suspicion[author] += 0.35
        elif SELF_DEFEND_RE.search(low) and not mentioned:
            mind.suspicion[author] += 0.04
        if private and ALLY_RE.search(low):
            mind.suspicion[author] -= 0.1

    def _observe(self, view: AgentView, mind: Mind) -> None:
        me = view.me
        for m in view.group:
            if m.id <= mind.seen_group:
                continue
            mind.seen_group = m.id
            if m.author_id is None or m.author_id == me or m.kind != "chat":
                continue
            mind.spoke[m.author_id] += 1
            self._learn_from_text(view, mind, m.author_id, m.text, m.id, 1.0, private=False)
        for m in view.dms:
            if m.id <= mind.seen_dm:
                continue
            mind.seen_dm = m.id
            if m.author_id is None or m.author_id == me:
                continue
            self._learn_from_text(view, mind, m.author_id, m.text, m.id, 0.8, private=True)
        # detective knowledge (private to this agent)
        for r in view.notebook:
            if r["isMafia"]:
                mind.known_mafia.add(r["targetId"])
                mind.suspicion[r["targetId"]] = 50.0
            else:
                mind.known_innocent.add(r["targetId"])
                mind.suspicion[r["targetId"]] = -50.0
        # whoever votes for me looks hostile
        for voter, target in view.votes.items():
            if target == me and (view.round, voter) not in mind.seen_votes:
                mind.seen_votes.add((view.round, voter))
                if voter not in mind.allies:
                    mind.suspicion[voter] += 0.3
        alive = self._alive_ids(view)
        mind.open_accusations = [(i, a) for i, a in mind.open_accusations if a in alive]

    # ------------------------------------------------------------ decisions
    def _score(self, view: AgentView, mind: Mind, pid: str) -> float:
        persona = self._persona(view.me)
        s = mind.suspicion[pid]
        s += 0.2 * len(mind.accusers[pid])
        if mind.spoke[pid] == 0 and self._chat_volume(mind) >= 8:
            s += 0.3
        if pid in mind.allies:
            s -= 0.6
        if pid in mind.claims and view.role != Role.MAFIA:
            s -= 0.2
        s += 0.25 * sum(1 for v in view.votes.values() if v == pid)
        s += mind.rng.gauss(0, 0.12 + persona.noise)
        return s

    def top_suspect(self, view: AgentView, mind: Mind) -> Optional[str]:
        cands = [c for c in self._alive_others(view) if c not in mind.known_innocent]
        if not cands:
            return None
        known = [c for c in cands if c in mind.known_mafia]
        if known:
            return known[0]
        scored = {c: self._score(view, mind, c) for c in cands}
        if view.role == Role.MAFIA:
            # Blend in: pile onto whoever the town already distrusts and
            # strike back at whoever is accusing us.
            attackers = {a for _, a in mind.open_accusations} | mind.accusers[view.me]
            for c in cands:
                scored[c] += 1.0 * len(mind.accusers[c] - {view.me})
                if c in attackers:
                    scored[c] += 0.7
        return max(scored, key=scored.get)

    def choose_vote(self, view: AgentView, mind: Mind) -> Optional[str]:
        return self.top_suspect(view, mind)

    def choose_night_target(self, view: AgentView, mind: Mind) -> Optional[str]:
        others = self._alive_others(view)
        if not others:
            return None
        rng = mind.rng
        if view.role == Role.MAFIA:
            attackers = mind.accusers[view.me]
            score = {}
            for c in others:
                s = rng.gauss(0, 0.5) + 0.05 * mind.spoke[c]
                claimed = mind.claims.get(c)
                s += 2.5 if claimed == "detective" else 1.5 if claimed == "doctor" else 0.0
                s += 0.8 if c in attackers else 0.0
                score[c] = s
            return max(score, key=score.get)
        if view.role == Role.DOCTOR:
            heat = len(mind.accusers[view.me])
            score = {}
            for c in others + [view.me]:
                s = rng.gauss(0, 0.6) + 0.05 * mind.spoke[c]
                if c == view.me:
                    s += 0.3 + 0.5 * heat
                if mind.claims.get(c) == "detective":
                    s += 2.0
                if c == mind.last_protected:
                    s -= 1.5
                score[c] = s
            return max(score, key=score.get)
        if view.role == Role.DETECTIVE:
            checked = {r["targetId"] for r in view.notebook}
            cands = [c for c in others if c not in checked]
            if not cands:
                return None
            score = {c: self._score(view, mind, c) + rng.gauss(0, 0.4) for c in cands}
            return max(score, key=score.get)
        return None

    # ------------------------------------------------------------ text generation
    def _pick(self, mind: Mind, persona: Personality, intent: str, fmt: dict) -> str:
        pool = list(T.get(intent, [])) + P.get(persona.key, {}).get(intent, []) * 2
        if fmt.get("t") == fmt.get("p"):  # never talk about the person we're answering
            pool = [x for x in pool if "{t}" not in x] or pool
        if not pool:
            pool = ["..."]
        text = ""
        for _ in range(6):
            text = mind.rng.choice(pool).format(**fmt)
            if text not in mind.recent_texts:
                break
        if not EMOJI_RE.search(text) and "⏳" not in text and mind.rng.random() < persona.emoji * 0.5:
            text += " " + mind.rng.choice(EMOJIS)
        mind.recent_texts = (mind.recent_texts + [text])[-8:]
        return text

    def compose(self, view: AgentView, mind: Mind, intent: str, ctx: dict) -> str:
        if intent == "reaction":
            return mind.rng.choice(REACTIONS)
        names = self._names(view)
        fmt = {"t": names.get(ctx.get("t"), "someone"), "p": names.get(ctx.get("p"), "friend"), "me": view.name}
        return self._pick(mind, self._persona(view.me), intent, fmt)

    async def _polish(self, view: AgentView, intent: str, draft: str, private: bool) -> str:
        """Let the LLM rephrase the rule-chosen message in character."""
        if not self.llm:
            return draft
        names = self._names(view)
        persona = self._persona(view.me)
        transcript = "\n".join(
            f"{names.get(m.author_id, 'Narrator')}: {m.text}" for m in view.group[-18:] if m.kind in ("chat", "announce")
        )
        alive = ", ".join(p["name"] for p in view.players if p["alive"])
        findings = "; ".join(
            f"{names[r['targetId']]} is {'MAFIA' if r['isMafia'] else 'Town'}" for r in view.notebook
        )
        secret = {
            Role.MAFIA: "You ARE the Mafia. Lie convincingly, deflect suspicion, never admit it.",
            Role.DETECTIVE: "You are the Detective. " + (f"Your findings: {findings}." if findings else "You have no findings yet."),
            Role.DOCTOR: "You are the Doctor (keep that secret unless it helps).",
            Role.TOWN: "You are plain Town. Be honest and sharp.",
        }[view.role]
        system = (
            f"You are {view.name}, a player in a 10-person Mafia chat game. Personality: {persona.label} "
            f"({persona.behavior}). {secret} Write ONE short in-character chat message (max 140 characters, "
            "casual, may use an emoji). Never say you are an AI. Never invent facts about who died or voted. "
            "Output only the message text."
        )
        user = (
            f"Alive players: {alive}\nRecent {'private' if private else 'group'} chat:\n{transcript or '(quiet)'}\n\n"
            f'Intent: {intent}. Draft to rephrase in your own voice, same meaning: "{draft}"'
        )
        out = await self.llm.complete(system, user)
        if not out:
            return draft
        out = out.strip().strip('"').strip()
        out = re.sub(rf"^{re.escape(view.name)}\s*:\s*", "", out)
        return out[:200] or draft

    # ------------------------------------------------------------ planning
    def _schedule(self, p: Pending) -> None:
        self.pending.append(p)

    def _plan_dm_replies(self, now: float, view: AgentView, mind: Mind) -> None:
        me = view.me
        for m in view.dms:
            if m.id in mind.replied_to or m.author_id in (None, me):
                continue
            mind.replied_to.add(m.id)
            self._schedule(
                Pending(now + self._pace(2.2, 6.0, mind), me, "dm", view.phase, view.round, "dm_reply", {"p": m.author_id, "text": m.text})
            )

    def _plan_day(self, now: float, view: AgentView, mind: Mind) -> None:
        g = self.game
        persona = self._persona(view.me)
        me = view.me
        if mind.round_seen != view.round:
            mind.round_seen = view.round
            mind.first_spoke = False
            mind.next_speak = now + self._pace(3, 12, mind) / max(persona.talk, 0.3)
            chance = 0.25 + 0.4 * persona.talk + (0.25 if persona.key in ("strategic", "persuasive") else 0.0)
            humans = [p.id for p in g.alive_humans() if p.id != me]
            if humans and mind.rng.random() < chance:
                mind.dm_at = now + self._pace(20, 90, mind)
                mind.dm_target = mind.rng.choice(humans)
            else:
                mind.dm_at = None

        # defend against accusations / answer name-mentions
        for m in view.group:
            if m.id in mind.replied_to or m.author_id in (None, me) or m.kind != "chat":
                continue
            if not re.search(r"\b" + re.escape(view.name) + r"\b", m.text, re.I):
                continue
            mind.replied_to.add(m.id)
            accused = any(i == m.id for i, _ in mind.open_accusations)
            asked = "?" in m.text and mind.rng.random() < 0.7
            if self._has_pending(me, ("group",)) or not (accused or asked):
                continue
            ctx = {"p": m.author_id, "t": self.top_suspect(view, mind)}
            self._schedule(
                Pending(now + self._pace(1.8, 4.5, mind), me, "group", view.phase, view.round, "defend" if accused else "reply", ctx)
            )
            mind.next_speak = max(mind.next_speak, now + self._pace(6, 12, mind))
            mind.open_accusations = [x for x in mind.open_accusations if x[0] != m.id]

        self._plan_dm_replies(now, view, mind)

        if now >= mind.next_speak and not self._has_pending(me, ("group",)):
            mind.next_speak = now + self._pace(9, 20, mind) / max(persona.talk, 0.15)
            intent, ctx = self._pick_spontaneous(view, mind)
            if intent:
                self._schedule(Pending(now + self._pace(0.8, 2.5, mind), me, "group", view.phase, view.round, intent, ctx))

        if mind.dm_at is not None and now >= mind.dm_at and mind.dm_target:
            tgt, mind.dm_at = mind.dm_target, None
            if g.players[tgt].alive:
                self._schedule(Pending(now, me, "dm", view.phase, view.round, "dm_open", {"p": tgt, "t": self.top_suspect(view, mind)}))

    def _pick_spontaneous(self, view: AgentView, mind: Mind) -> tuple[str, dict]:
        persona = self._persona(view.me)
        names = self._names(view)
        alive = self._alive_ids(view)
        top = self.top_suspect(view, mind)
        options: list[tuple[str, float, dict]] = []

        for t in mind.known_mafia:  # Detective with proof
            if t not in mind.announced_claims and t in alive:
                options.append(("claim_mafia", 6.0, {"t": t}))
        if not mind.first_spoke:  # react to the morning announcement
            last = next((m for m in reversed(view.group) if m.kind == "announce" and m.text.startswith("☀️")), None)
            if last and "was killed" in last.text:
                line = last.text.split("\n")[1] if "\n" in last.text else last.text
                victim = next((i for i, n in names.items() if n in line), None)
                if victim:
                    options.append(("mourn", 6.0, {"t": victim}))
            elif last and "saved" in last.text:
                options.append(("relief", 2.0, {}))
        if top:
            options.append(("accuse", 2.0 + 3.0 * persona.aggression, {"t": top}))
        for t, accusers in mind.accusers.items():  # back up someone else's accusation
            backers = [a for a in accusers if a != view.me and a in alive]
            if t in alive and t != view.me and backers and t not in mind.known_innocent:
                options.append(("agree", 1.5, {"t": t, "p": backers[0]}))
                break
        silent = [c for c in self._alive_others(view) if mind.spoke[c] == 0] if self._chat_volume(mind) >= 8 else []
        if silent:
            bonus = 1.0 if persona.key in ("analytical", "skeptical") else 0.0
            options.append(("silent", 1.2 + bonus, {"t": mind.rng.choice(silent)}))
        others = self._alive_others(view)
        if others:
            options.append(("question", 1.5, {"t": mind.rng.choice(others)}))
        options.append(("reaction", 0.3 + persona.emoji, {}))
        if 0 < view.seconds_left < 60:
            options.append(("hurry", 2.0, {}))
        if view.phase == Phase.VOTING:
            options = [o for o in options if o[0] in ("accuse", "agree", "question", "reaction", "hurry")]
            if mind.rng.random() < 0.6:
                return "", {}
        if not options:
            return "", {}
        r = mind.rng.uniform(0, sum(w for _, w, _ in options))
        acc = 0.0
        for intent, w, ctx in options:
            acc += w
            if r <= acc:
                if intent == "claim_mafia":
                    mind.announced_claims.add(ctx["t"])
                mind.first_spoke = True
                return intent, ctx
        return "", {}

    def _plan_voting(self, now: float, view: AgentView, mind: Mind) -> None:
        me = view.me
        self._plan_dm_replies(now, view, mind)
        if me not in view.votes and not self._has_pending(me, ("vote",)):
            target = self.choose_vote(view, mind)
            if target:
                delay = mind.rng.uniform(1.5, max(2.0, max(view.seconds_left, 3.0) * 0.65)) * self.pace
                if mind.vote_announced_round != view.round and mind.rng.random() < 0.45 and delay > 3 * self.pace:
                    mind.vote_announced_round = view.round
                    self._schedule(Pending(now + delay * 0.6, me, "group", view.phase, view.round, "announce_vote", {"t": target}))
                self._schedule(Pending(now + delay, me, "vote", view.phase, view.round, "", {"t": target}))
        if not self._has_pending(me, ("group",)) and now >= mind.next_speak:
            mind.next_speak = now + self._pace(8, 16, mind) / max(self._persona(me).talk, 0.2)
            intent, ctx = self._pick_spontaneous(view, mind)
            if intent:
                self._schedule(Pending(now + self._pace(0.8, 2.5, mind), me, "group", view.phase, view.round, intent, ctx))

    def _plan_night(self, now: float, view: AgentView, mind: Mind) -> None:
        me = view.me
        self._plan_dm_replies(now, view, mind)
        if view.role == Role.TOWN or view.night_acted or self._has_pending(me, ("night",)):
            return
        target = self.choose_night_target(view, mind)
        if target:
            hi = max(2.0, min(6.0, view.seconds_left * 0.6))
            self._schedule(Pending(now + mind.rng.uniform(1.5, hi) * self.pace, me, "night", view.phase, view.round, "", {"t": target}))

    # ------------------------------------------------------------ execution
    async def step(self) -> bool:
        """Plan and execute whatever is due. Returns True if the game changed."""
        g = self.game
        if g.phase in (Phase.LOBBY, Phase.ENDED, Phase.ROLE_REVEAL):
            self.pending.clear()
            return False
        now = g.clock()
        before = g.version
        for agent in self._agents():
            view = g.agent_view(agent.id)
            mind = self._mind(agent.id)
            self._observe(view, mind)
            if view.phase == Phase.DAY:
                self._plan_day(now, view, mind)
            elif view.phase == Phase.VOTING:
                self._plan_voting(now, view, mind)
            elif view.phase == Phase.NIGHT:
                self._plan_night(now, view, mind)
        due = [p for p in self.pending if p.due <= now]
        self.pending = [p for p in self.pending if p.due > now]
        due = [p for p in due if p.phase == g.phase and p.round == g.round and g.players[p.agent].alive]
        if due:
            await asyncio.gather(*(self._execute(p) for p in due))
        return g.version != before

    async def _execute(self, p: Pending) -> None:
        g = self.game
        try:
            view = g.agent_view(p.agent)
            mind = self._mind(p.agent)
            if p.kind == "vote":
                g.cast_vote(p.agent, p.ctx["t"])
            elif p.kind == "night":
                g.night_action(p.agent, p.ctx["t"])
                if view.role == Role.DOCTOR:
                    mind.last_protected = p.ctx["t"]
            elif p.kind == "group":
                draft = self.compose(view, mind, p.intent, p.ctx)
                text = await self._polish(view, p.intent, draft, private=False)
                if g.phase == p.phase and g.players[p.agent].alive:
                    g.post_group(p.agent, text)
            elif p.kind == "dm":
                peer = p.ctx["p"]
                if p.intent == "dm_reply":
                    intent, ctx = self._dm_intent(view, mind, peer, p.ctx["text"])
                else:
                    intent, ctx = "dm_open", p.ctx
                draft = self.compose(view, mind, intent, ctx)
                text = await self._polish(view, intent, draft, private=True)
                if g.players[peer].alive and g.players[p.agent].alive:
                    g.post_dm(p.agent, peer, text)
        except GameError as exc:
            log.debug("AI action rejected (%s): %s", p.kind, exc)
        except Exception:  # pragma: no cover - one agent must never kill the loop
            log.exception("AI action failed")

    def _dm_intent(self, view: AgentView, mind: Mind, peer: str, text: str) -> tuple[str, dict]:
        mentioned = self._mentions(view, text, exclude=(peer,))
        mafia = view.role == Role.MAFIA
        if ALLY_RE.search(text.lower()):
            if mafia or mind.suspicion[peer] < 0.8:
                mind.allies.add(peer)
                mind.suspicion[peer] -= 0.3
                return "dm_accept", {}
            return "dm_decline", {}
        if view.me in mentioned and ACCUSE_RE.search(text):
            mind.suspicion[peer] += 0.3
            return "dm_accused", {}
        if mentioned and ACCUSE_RE.search(text):
            t = mentioned[0]
            if mafia or mind.suspicion[t] > 0.4:
                return "dm_agree", {"t": t}
            return "dm_doubt", {"t": t}
        if "?" in text:
            t = self.top_suspect(view, mind)
            if t:
                return "dm_lean", {"t": t}
        return "dm_default", {}
