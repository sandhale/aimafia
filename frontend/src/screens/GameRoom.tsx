import { Check, Clock, Eye, Info, MessageCircle, Moon, Send, Skull, Smile, Sun, Users, Vote, Sliders, Search as SearchIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ChatMessage, GameState, PhaseName, PlayerView } from "../types";
import { fmtTime, useCountdown } from "../useGame";
import { Avatar, EMOJIS, Logo, ROLE_META, StopGameButton } from "../ui";

type Send = (p: Record<string, unknown>) => void;
type Tab = "players" | "chat" | "actions";

const PHASE_META: Record<string, { title: string; subtitle: string; icon: typeof Sun; cls: string; banner: string }> = {
  day: { title: "Daytime", subtitle: "Town square is open", icon: Sun, cls: "day", banner: "☀️ Day" },
  voting: { title: "Voting", subtitle: "Choose carefully", icon: Vote, cls: "voting", banner: "🗳️ Time to vote" },
  night: { title: "Nighttime", subtitle: "The city is sleeping", icon: Moon, cls: "night", banner: "🌙 Night falls" },
};

export default function GameRoom({ state, send, clockOffset }: { state: GameState; send: Send; clockOffset: number }) {
  const [tab, setTab] = useState<Tab>("chat");
  const [thread, setThread] = useState<string | null>(null);
  const [seen, setSeen] = useState<Record<string, number>>({});
  const [banner, setBanner] = useState<{ key: string; text: string } | null>(null);

  const phase = state.phase as PhaseName;
  const meta = PHASE_META[phase] ?? PHASE_META.day;
  const left = useCountdown(state.deadline, clockOffset);
  const total = state.deadline ? Math.max(1, (state.deadline - state.phaseStarted) / 1000) : 1;
  const pct = left === null ? 0 : Math.min(100, Math.max(0, (left / total) * 100));
  const byId = useMemo(() => Object.fromEntries(state.players.map((p) => [p.id, p])), [state.players]);
  const alivePlayers = state.players.filter((p) => p.alive);

  // phase/round banner
  const phaseKey = `${state.round}-${phase}`;
  useEffect(() => {
    const text = phase === "day" ? `${meta.banner} ${state.round}` : meta.banner;
    setBanner({ key: phaseKey, text });
    const t = window.setTimeout(() => setBanner(null), 2600);
    return () => window.clearTimeout(t);
  }, [phaseKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // threads that no longer exist (peer died) fall back to the town square
  useEffect(() => {
    if (thread && !byId[thread]) setThread(null);
  }, [thread, byId]);

  // mark open thread as read
  useEffect(() => {
    if (!thread) return;
    const msgs = state.dms[thread] ?? [];
    const last = msgs.length ? msgs[msgs.length - 1].id : 0;
    setSeen((s) => (s[thread] === last ? s : { ...s, [thread]: last }));
  }, [thread, state.dms]);

  const unread = (pid: string) =>
    pid === thread ? 0 : (state.dms[pid] ?? []).filter((m) => m.authorId === pid && m.id > (seen[pid] ?? 0)).length;
  const totalUnread = state.players.reduce((n, p) => n + unread(p.id), 0);

  // On phones the controls live on their own tab: flag it when the player still has something to do.
  const me = state.you;
  const needsAction =
    me.alive &&
    ((phase === "voting" && !me.vote) ||
      (phase === "night" && me.role !== "town" && !me.nightTarget));

  const openThread = (pid: string | null) => {
    setThread(pid);
    setTab("chat");
  };

  return (
    <div className={`shell ${phase === "night" ? "night" : phase === "voting" ? "day-vote light" : "light"}`}>
      {banner && (
        <div className="banner" key={banner.key} role="status">
          {banner.text}
        </div>
      )}
      <div className="room container">
        <header className="topbar room-head">
          <div className="row" style={{ gap: "0.75rem" }}>
            <Logo compact />
            <div>
              <p className="display room-name" style={{ fontSize: "1rem", lineHeight: 1.1 }}>Midnight City</p>
              <p className="t-muted" style={{ fontSize: "0.65rem", fontWeight: 900, letterSpacing: "0.12em", textTransform: "uppercase" }}>
                Round {state.round} · {alivePlayers.length}/{state.totalSeats} alive
              </p>
            </div>
          </div>
          <div className="row" style={{ gap: "0.5rem" }}>
            <div className={`phase-pill ${meta.cls}`}>
              <meta.icon size={16} /> <span className="phase-title">{meta.title}</span>
            </div>
            <div className="phase-pill" style={{ background: "var(--panel)", border: "1px solid var(--border)" }}>
              <Clock size={16} className="t-muted" /> <span className="mono">{fmtTime(left)}</span>
            </div>
          </div>
        </header>

        <div className="room-body">
          <PlayersPane state={state} thread={thread} tab={tab} unread={unread} openThread={openThread} />
          <ChatPane state={state} send={send} thread={thread} tab={tab} byId={byId} setThread={openThread} />
          <ActionsPane state={state} send={send} tab={tab} left={left} pct={pct} meta={meta} byId={byId} />
        </div>

        <nav className="tabbar mobile-only" aria-label="Game panels">
          {([
            ["players", Users],
            ["chat", MessageCircle],
            ["actions", Sliders],
          ] as const).map(([k, Icon]) => (
            <button key={k} className={`tab ${tab === k ? "on" : ""}`} onClick={() => setTab(k)} aria-current={tab === k ? "page" : undefined}>
              <Icon size={18} /> {k}
              {k === "chat" && totalUnread > 0 && <span className="unread">{totalUnread}</span>}
              {k === "actions" && needsAction && tab !== "actions" && <span className="unread pulse" aria-label="Action needed">!</span>}
            </button>
          ))}
        </nav>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ left: players */
function PlayersPane({ state, thread, tab, unread, openThread }: { state: GameState; thread: string | null; tab: Tab; unread: (id: string) => number; openThread: (id: string | null) => void }) {
  const canWhisper = state.you.alive && (state.phase === "day" || state.phase === "voting" || state.phase === "night");
  return (
    <section className={`panel pane ${tab === "players" ? "" : "mobile-hidden"}`} aria-label="Players">
      <div className="pane-head">
        <div>
          <p className="eyebrow t-muted">Suspect board</p>
          <p className="t-muted" style={{ fontSize: "0.75rem", fontWeight: 800, marginTop: "0.25rem" }}>
            {state.players.filter((p) => p.alive).length} still in the game
          </p>
        </div>
      </div>
      <div className="pane-scroll" style={{ padding: "0.5rem" }}>
        <button className={`player-row ${thread === null ? "active" : ""}`} style={{ width: "100%", textAlign: "left" }} onClick={() => openThread(null)}>
          <span className="avatar sm" style={{ background: "var(--secondary)", color: "var(--secondary-foreground)", boxShadow: "none" }}><Users size={16} /></span>
          <span className="grow" style={{ fontWeight: 800, fontSize: "0.9rem" }}>Town square</span>
        </button>
        {state.players.map((p) => (
          <div key={p.id} className={`player-row ${p.alive ? "" : "dead"} ${thread === p.id ? "active" : ""}`}>
            <Avatar name={p.name} tone={p.tone} alive={p.alive} size="sm" />
            <div className="grow">
              <p className="pname truncate" style={{ fontWeight: 800, fontSize: "0.9rem" }}>
                {p.name}{p.isYou && <span className="t-primary" style={{ fontSize: "0.75rem" }}> (You)</span>}
              </p>
              <p className="t-muted row" style={{ fontSize: "0.7rem", fontWeight: 800, gap: "0.3rem" }}>
                <span className={`dot ${p.alive ? "" : "off"}`} /> {p.alive ? "Alive" : "Eliminated"}
              </p>
            </div>
            {!p.isYou && p.alive && canWhisper && (
              <button className="icon-btn" aria-label={`Private chat with ${p.name}`} onClick={() => openThread(p.id)} style={{ position: "relative" }}>
                <MessageCircle size={17} />
                {unread(p.id) > 0 && <span className="unread" style={{ position: "absolute", top: -4, right: -4 }}>{unread(p.id)}</span>}
              </button>
            )}
          </div>
        ))}
        <p className="notice" style={{ margin: "0.75rem 0.25rem" }}>
          <Eye size={16} style={{ flexShrink: 0, marginTop: 2 }} /> Roles and human/AI identities are hidden until the final reveal.
        </p>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ centre: chat */
function ChatPane({ state, send, thread, tab, byId, setThread }: { state: GameState; send: Send; thread: string | null; tab: Tab; byId: Record<string, PlayerView>; setThread: (id: string | null) => void }) {
  const [text, setText] = useState("");
  const [emoji, setEmoji] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const me = state.you;

  const phase = state.phase;
  const peer = thread ? byId[thread] : null;
  const msgs: ChatMessage[] = thread ? state.dms[thread] ?? [] : state.group;

  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [msgs.length, thread, tab]);

  let closed = "";
  if (!me.alive) closed = "You're out - spectating. Eliminated players can't message or vote.";
  else if (thread) {
    if (!peer?.alive) closed = `${peer?.name ?? "That player"} is out of the game.`;
    else if (!["day", "voting", "night"].includes(phase)) closed = "Private chat opens once the day begins.";
  } else if (phase === "night") closed = "The town is asleep. Whisper to someone privately instead. 🤫";
  else if (!["day", "voting"].includes(phase)) closed = "The town square opens at dawn.";

  const mafiaTip = thread && me.role === "mafia" && phase === "night" && peer?.alive;
  const submit = () => {
    const t = text.trim();
    if (!t || closed) return;
    send(thread ? { type: "dm", to: thread, text: t } : { type: "chat", text: t });
    setText("");
    setEmoji(false);
  };

  return (
    <section className={`panel pane ${tab === "chat" ? "" : "mobile-hidden"}`} aria-label="Chat">
      <div className="pane-head">
        <div className="chat-tabs">
          <button className={`tabpill ${thread === null ? "on" : ""}`} onClick={() => setThread(null)}><Users size={15} /> Town square</button>
          {peer && <button className="tabpill on"><MessageCircle size={15} /> {peer.name}</button>}
        </div>
        <span className="t-muted row" style={{ fontSize: "0.7rem", fontWeight: 900, gap: "0.35rem" }}>
          <span className="dot pulse" /> {thread ? "Private" : "Live chat"}
        </span>
      </div>

      <div className="pane-scroll" ref={scroller}>
        <div className="messages">
          {msgs.length === 0 && (
            <p className="t-muted" style={{ textAlign: "center", fontWeight: 700, padding: "2rem 1rem", fontSize: "0.9rem" }}>
              {thread ? `Start a private chat with ${peer?.name}. Only you two can see it.` : "It's quiet... for now."}
            </p>
          )}
          {msgs.map((m) => {
            if (m.kind === "announce") {
              const cls = m.text.includes("💀") || m.text.includes("🔪") ? "death" : m.text.includes("🩺") || m.text.includes("🏆") ? "good" : "";
              return <div key={m.id} className={`announce ${cls}`}>{m.text}</div>;
            }
            if (m.authorId === null) return <div key={m.id} className="private-note">{m.text}</div>;
            const author = byId[m.authorId];
            const mine = m.authorId === me.id;
            return (
              <div key={m.id} className={`msg ${mine ? "mine" : ""}`}>
                {author && <Avatar name={author.name} tone={author.tone} alive={author.alive} size="sm" />}
                <div className="bubble">
                  {!mine && <span className="who">{author?.name ?? "?"}</span>}
                  {m.text}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {closed ? (
        <div className="closed-bar">{closed}</div>
      ) : (
        <div className="composer">
          {mafiaTip && (
            <p className="t-accent row" style={{ fontSize: "0.75rem", fontWeight: 800, marginBottom: "0.5rem" }}>
              <Skull size={14} /> Send just 💀 to eliminate {peer?.name} tonight. They won't see it.
            </p>
          )}
          {emoji && (
            <div className="emoji-pop" role="listbox" aria-label="Emoji picker">
              {EMOJIS.map((e) => (
                <button key={e} onClick={() => setText((t) => t + e)} aria-label={`Insert ${e}`}>{e}</button>
              ))}
            </div>
          )}
          <div className="composer-row">
            <button className="icon-btn" onClick={() => setEmoji((v) => !v)} aria-label="Emoji picker"><Smile size={20} /></button>
            <input
              className="input"
              enterKeyHint="send"
              autoComplete="off"
              value={text}
              maxLength={280}
              placeholder={thread ? `Whisper to ${peer?.name}...` : "Say something to the town..."}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && submit()}
              aria-label="Message"
            />
            <button className="btn hero" style={{ width: "2.75rem", padding: 0, height: "2.75rem" }} onClick={submit} disabled={!text.trim()} aria-label="Send"><Send size={18} /></button>
          </div>
        </div>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ right: controls */
function ActionsPane({ state, send, tab, left, pct, meta, byId }: { state: GameState; send: Send; tab: Tab; left: number | null; pct: number; meta: (typeof PHASE_META)[string]; byId: Record<string, PlayerView> }) {
  const me = state.you;

  const role = me.role!;
  const rm = ROLE_META[role];
  const phase = state.phase;
  const lastVote = state.voteHistory[state.voteHistory.length - 1];

  return (
    <section className={`pane ${tab === "actions" ? "" : "mobile-hidden"}`} style={{ gap: "0.9rem", overflowY: "auto" }} aria-label="Game controls">
      <div className={`role-banner ${role}`}>
        <span className="ico"><rm.icon size={22} /></span>
        <div className="grow">
          <p className="eyebrow" style={{ opacity: 0.7, fontSize: "0.62rem" }}>Your secret role</p>
          <p className="display" style={{ fontSize: "1.2rem" }}>{rm.title}</p>
        </div>
      </div>

      <div className={`panel timer-card ${phase === "voting" ? "voting" : ""}`}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <p className="eyebrow t-muted">Time left</p>
            <p className={`timer ${phase === "voting" ? "t-destructive" : ""}`}>{fmtTime(left)}</p>
          </div>
          <div style={{ textAlign: "right" }}>
            <p className={`display phase-title-text ${phase === "voting" ? "t-destructive" : ""}`} style={{ fontSize: "1.1rem" }}>{meta.title}</p>
            <p className="t-muted" style={{ fontSize: "0.75rem", fontWeight: 800 }}>{meta.subtitle}</p>
          </div>
        </div>
        <div className="bar"><i style={{ width: `${pct}%` }} /></div>
      </div>

      {!me.alive && (
        <div className="panel" style={{ padding: "1.1rem" }}>
          <p className="display row" style={{ fontSize: "1.1rem", gap: "0.5rem" }}><Eye size={18} className="t-sky" /> You're spectating</p>
          <p className="t-muted" style={{ fontSize: "0.85rem", fontWeight: 700, marginTop: "0.4rem" }}>
            You can watch the town square, but you can't speak, vote or reveal anything to the living.
          </p>
        </div>
      )}

      {phase === "day" && me.alive && (
        <div className="panel col" style={{ padding: "1.1rem", gap: "0.75rem" }}>
          <h3 className="display" style={{ fontSize: "1.1rem" }}>Ready to vote?</h3>
          <p className="t-muted" style={{ fontSize: "0.85rem", fontWeight: 700 }}>
            When every living human is ready, voting starts early. {state.readyCount}/{state.humansAlive} ready.
          </p>
          <button className={`btn lg block ${me.readyToVote ? "night" : "sun"}`} onClick={() => send({ type: "ready", ready: !me.readyToVote })}>
            {me.readyToVote ? <><Check size={18} /> Ready - tap to undo</> : <><Vote size={18} /> I'm ready to vote</>}
          </button>
        </div>
      )}

      {phase === "voting" && me.alive && <VotePanel state={state} send={send} byId={byId} />}
      {phase === "voting" && !me.alive && <TallyOnly state={state} />}
      {phase === "night" && me.alive && <NightPanel state={state} send={send} />}
      {phase === "night" && !me.alive && (
        <div className="note-box"><Moon size={18} className="t-sky" style={{ marginBottom: "0.4rem" }} /> The city is sleeping. Watch from the shadows.</div>
      )}

      {role === "detective" && (
        <div className="panel" style={{ padding: "1.1rem" }}>
          <h3 className="row t-primary" style={{ fontSize: "0.75rem", fontWeight: 900, letterSpacing: "0.12em", textTransform: "uppercase", gap: "0.5rem" }}>
            <SearchIcon size={16} /> Detective's notebook
          </h3>
          {me.notebook.length === 0 ? (
            <p className="t-muted" style={{ fontSize: "0.85rem", fontWeight: 700, marginTop: "0.5rem" }}>No findings yet. Investigate someone at night.</p>
          ) : (
            <ul className="col" style={{ listStyle: "none", gap: "0.5rem", marginTop: "0.75rem" }}>
              {me.notebook.map((n) => (
                <li key={n.round} className="row" style={{ gap: "0.6rem", fontWeight: 800, fontSize: "0.9rem" }}>
                  <span className="chip ghost">N{n.round}</span>
                  <span className="grow truncate">{byId[n.targetId]?.name}</span>
                  <span className={`chip ${n.isMafia ? "mafia" : "town"}`}>{n.isMafia ? "💀 Mafia" : "Not Mafia"}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {lastVote && phase !== "voting" && (
        <div className="panel" style={{ padding: "1.1rem" }}>
          <h3 className="eyebrow t-muted">Last vote · Day {lastVote.round}</h3>
          <ul className="col" style={{ listStyle: "none", gap: "0.3rem", marginTop: "0.6rem", fontSize: "0.82rem", fontWeight: 700 }}>
            {Object.entries(lastVote.votes).map(([voter, target]) => (
              <li key={voter} className="row"><span className="grow truncate">{byId[voter]?.name}</span><span className="t-muted">→</span><span className="grow truncate" style={{ textAlign: "right" }}>{byId[target]?.name}</span></li>
            ))}
          </ul>
        </div>
      )}

      <div className="panel" style={{ padding: "1.1rem" }}>
        <h3 className="eyebrow t-muted row" style={{ gap: "0.5rem" }}><Info size={16} /> Tip</h3>
        <p className="t-muted" style={{ fontSize: "0.8rem", fontWeight: 700, marginTop: "0.4rem", lineHeight: 1.5 }}>
          Tap the message icon beside a player to start a private alliance. Anyone you whisper to could be an AI - or the Mafia.
        </p>
      </div>

      {me.isHost && <StopGameButton send={send} />}
    </section>
  );
}

function TallyOnly({ state }: { state: GameState }) {
  const tally = tallyOf(state.votes);
  return (
    <div className="panel" style={{ padding: "1.1rem" }}>
      <h3 className="display" style={{ fontSize: "1.1rem" }}>Votes so far</h3>
      <p className="t-muted" style={{ fontSize: "0.85rem", fontWeight: 700, marginTop: "0.4rem" }}>
        {Object.keys(state.votes).length} cast · {Object.keys(tally).length ? "tallying..." : "waiting for the first vote"}
      </p>
    </div>
  );
}

function tallyOf(votes: Record<string, string>) {
  const t: Record<string, number> = {};
  Object.values(votes).forEach((v) => (t[v] = (t[v] ?? 0) + 1));
  return t;
}

function VotePanel({ state, send, byId }: { state: GameState; send: Send; byId: Record<string, PlayerView> }) {
  const [pick, setPick] = useState<string | null>(state.you.vote);
  const tally = tallyOf(state.votes);
  const options = state.players.filter((p) => p.alive && !p.isYou);
  useEffect(() => setPick(state.you.vote), [state.you.vote]);
  return (
    <div className="panel" style={{ padding: "1.1rem" }}>
      <h3 className="display" style={{ fontSize: "1.1rem" }}>Who is the Mafia?</h3>
      <p className="t-muted" style={{ fontSize: "0.8rem", fontWeight: 700, marginTop: "0.25rem" }}>
        {Object.keys(state.votes).length}/{state.players.filter((p) => p.alive).length} votes cast. Ties mean nobody is eliminated.
      </p>
      <div className="col" style={{ gap: "0.5rem", marginTop: "0.9rem" }}>
        {options.map((p) => (
          <button key={p.id} className={`vote-opt ${pick === p.id ? "sel" : ""}`} onClick={() => setPick(p.id)}>
            <Avatar name={p.name} tone={p.tone} size="sm" />
            <span className="grow truncate" style={{ fontWeight: 800 }}>{p.name}</span>
            {tally[p.id] > 0 && <span className="tally">{tally[p.id]}</span>}
            <span className="radio">{pick === p.id && <Check size={12} />}</span>
          </button>
        ))}
      </div>
      <button className="btn coral lg block" style={{ marginTop: "1rem" }} disabled={!pick || pick === state.you.vote} onClick={() => pick && send({ type: "vote", target: pick })}>
        <Vote size={18} /> {state.you.vote ? (pick === state.you.vote ? `Voted for ${byId[state.you.vote]?.name}` : "Change my vote") : "Cast my vote"}
      </button>
    </div>
  );
}

function NightPanel({ state, send }: { state: GameState; send: Send }) {
  const me = state.you;

  const role = me.role!;
  const [pick, setPick] = useState<string | null>(me.nightTarget);
  useEffect(() => setPick(me.nightTarget), [me.nightTarget]);

  if (role === "town") {
    return (
      <div className="note-box">
        <Moon size={18} className="t-sky" style={{ marginBottom: "0.4rem" }} />
        <p style={{ fontWeight: 800 }}>You rest tonight.</p>
        <p className="t-muted" style={{ marginTop: "0.25rem" }}>Morning always brings a new clue. You can still whisper privately.</p>
      </div>
    );
  }
  const cfg = {
    mafia: { title: "Choose your victim", btn: "💀 Send kill request", done: "Kill request submitted", cls: "sel", variant: "coral", self: false },
    doctor: { title: "Who needs protecting?", btn: "Protect", done: "Protection set", cls: "sel-primary", variant: "hero", self: true },
    detective: { title: "Who do you suspect?", btn: "Investigate", done: "Investigation complete", cls: "sel-sky", variant: "sky", self: false },
  }[role];
  const checked = new Set(me.notebook.map((n) => n.targetId));
  const options = state.players.filter((p) => p.alive && (cfg.self || !p.isYou) && !(role === "detective" && checked.has(p.id)));
  const locked = role === "detective" && me.nightActed;

  return (
    <div className="panel" style={{ padding: "1.1rem" }}>
      <h3 className="display" style={{ fontSize: "1.1rem" }}>{cfg.title}</h3>
      <p className="t-muted" style={{ fontSize: "0.8rem", fontWeight: 700, marginTop: "0.25rem" }}>{ROLE_META[role].action}</p>
      <div className="col" style={{ gap: "0.5rem", marginTop: "0.9rem" }}>
        {options.map((p) => (
          <button key={p.id} disabled={locked} className={`vote-opt ${pick === p.id ? cfg.cls : ""}`} onClick={() => setPick(p.id)}>
            <Avatar name={p.name} tone={p.tone} size="sm" />
            <span className="grow truncate" style={{ fontWeight: 800 }}>{p.name}{p.isYou ? " (You)" : ""}</span>
            <span className="radio">{pick === p.id && <Check size={12} />}</span>
          </button>
        ))}
      </div>
      <button
        className={`btn ${cfg.variant} lg block`}
        style={{ marginTop: "1rem" }}
        disabled={!pick || locked || pick === me.nightTarget}
        onClick={() => pick && send({ type: "night", target: pick })}
      >
        {me.nightTarget && pick === me.nightTarget ? <><Check size={18} /> {cfg.done}</> : cfg.btn}
      </button>
      {role === "mafia" && me.nightTarget && (
        <p className="private-note" style={{ marginTop: "0.75rem", textAlign: "center" }}>💀 Kill request submitted for {state.players.find((p) => p.id === me.nightTarget)?.name}.</p>
      )}
      {role === "mafia" && (
        <p className="t-muted" style={{ fontSize: "0.75rem", fontWeight: 700, marginTop: "0.6rem" }}>
          Tip: you can also open a private chat and send only 💀.
        </p>
      )}
    </div>
  );
}
