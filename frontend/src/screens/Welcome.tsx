import { ArrowRight, Bot, Eye, Flame, Info, MessageCircle, Moon, Play, ShieldCheck, Sparkles, Users, Vote } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { createGame, getGameCount, joinGame } from "../api";
import type { Session } from "../types";
import { Avatar, CREW, Dialog, Logo, ROLE_META } from "../ui";

const STEPS = [
  { icon: MessageCircle, n: "01", title: "Talk. Bluff. Deflect.", text: "Chat with the whole town or privately build an alliance. Everyone has a story.", color: "t-sky", bg: "bg-sky10" },
  { icon: Vote, n: "02", title: "Vote with your gut.", text: "Spot the shaky alibi and convince the crew. A tied vote saves everyone - for now.", color: "t-sun", bg: "bg-sun10" },
  { icon: Moon, n: "03", title: "Survive the night.", text: "Investigate, protect, or strike in secret. Morning always brings a new clue.", color: "t-primary", bg: "bg-primary10" },
];

type Mode = "create" | "join" | null;

const digitsOf = (s: string) => s.replace(/\D/g, "").slice(0, 6);

export default function Welcome({ initialCode, onSession }: { initialCode: string; onSession: (s: Session) => void }) {
  const [mode, setMode] = useState<Mode>(initialCode ? "join" : null);
  const [code, setCode] = useState(digitsOf(initialCode)); // only the 6 digits; "MAF-" is shown as a fixed prefix
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [games, setGames] = useState<number | null>(null);

  useEffect(() => {
    getGameCount().then(setGames).catch(() => setGames(null));
  }, []);

  useEffect(() => {
    if (initialCode) {
      setCode(digitsOf(initialCode));
      setMode("join");
    }
  }, [initialCode]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const s = mode === "create" ? await createGame(name) : await joinGame(`MAF-${code}`, name);
      onSession(s);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const close = () => {
    setMode(null);
    setError("");
  };

  return (
    <div className="shell">
      <header className="container topbar">
        <a href="#top"><Logo /></a>
        <nav className="nav" aria-label="Main navigation">
          <a href="#how-to-play">How to play</a>
          <a href="#crew">Meet the crew</a>
          <a href="#roles">Secret roles</a>
        </nav>
        <button className="btn night pill" onClick={() => setMode("join")}>
          Join with code <ArrowRight size={16} />
        </button>
      </header>

      <main id="top">
        <section className="container hero-grid">
          <div>
            <div className="pill primary" style={{ marginBottom: "1.5rem" }}>
              <Sparkles size={16} /> Friends + AI. One mystery.
            </div>
            <h1 className="h1">
              Trust no one.
              <span style={{ display: "block", marginTop: "0.5rem", color: "var(--primary)" }}>Suspect everyone.</span>
            </h1>
            <p className="lead" style={{ marginTop: "1.5rem" }}>
              Create a room, invite friends and AI rivals, then chat, vote, and uncover the secret Mafia. Ten players,
              one Game ID, and a full game in under a minute.
            </p>
            <div className="row" style={{ marginTop: "2rem", flexWrap: "wrap", gap: "0.75rem" }}>
              <button className="btn hero xl" onClick={() => setMode("create")}>
                Create a game <ArrowRight size={20} />
              </button>
              <a className="btn night xl" href="#how-to-play">
                <Play size={18} fill="currentColor" /> How to play
              </a>
            </div>
            <div className="row t-muted" style={{ marginTop: "2rem", gap: "1.5rem", flexWrap: "wrap", fontSize: "0.875rem", fontWeight: 800 }}>
              <span className="row"><Users size={16} className="t-sky" /> 10 players</span>
              <span className="row"><ShieldCheck size={16} className="t-accent" /> 1 secret Mafia</span>
              <span className="row"><Flame size={16} className="t-primary" /> Endless drama</span>
            </div>
            <p className="notice" style={{ marginTop: "1.5rem", maxWidth: "34rem" }}>
              <Info size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              AI agents may be playing alongside humans in every game - and they won't tell you which is which.
            </p>
          </div>

          <div>
            <img
              className="hero-img"
              src="/hero.png"
              width={1466}
              height={1073}
              alt="Live in Midnight City: a detective with a magnifying glass, a red-haired friend and a doctor on a lamp-lit night street. The crew is ready - 9 AI rivals can join instantly."
              fetchPriority="high"
            />
          </div>
        </section>

        <section id="how-to-play" className="container section">
          <p className="eyebrow t-primary">How to play</p>
          <h2>Easy to learn. Hard to bluff.</h2>
          <p className="lead" style={{ marginTop: "1rem" }}>Three steps. Ten suspicious citizens. Only one way to clear your name.</p>
          <div className="grid-3">
            {STEPS.map((s) => (
              <article key={s.n} className="panel step">
                <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                  <span className={`step-icon ${s.bg} ${s.color}`}><s.icon size={28} /></span>
                  <span className="display t-muted" style={{ fontSize: "2rem", opacity: 0.3 }}>{s.n}</span>
                </div>
                <h3 className="display" style={{ fontSize: "1.5rem", marginTop: "1.5rem" }}>{s.title}</h3>
                <p className="t-muted" style={{ marginTop: "0.5rem", fontWeight: 600 }}>{s.text}</p>
              </article>
            ))}
          </div>
        </section>

        <section id="crew" className="container section">
          <p className="eyebrow t-sky">Meet the crew</p>
          <h2>AI rivals with real personalities.</h2>
          <p className="lead" style={{ marginTop: "1rem" }}>
            They remember accusations, hold grudges, form alliances, and bluff when they're the Mafia.
          </p>
          <div className="grid-crew">
            {CREW.map((c) => (
              <article key={c.name} className="raised" style={{ padding: "1rem", display: "flex", gap: "0.75rem", alignItems: "center" }}>
                <Avatar name={c.name} tone={c.tone} />
                <div className="grow">
                  <p className="display truncate" style={{ fontSize: "1.1rem" }}>{c.name}</p>
                  <p className="t-muted truncate" style={{ fontSize: "0.75rem", fontWeight: 800 }}>{c.personality}</p>
                </div>
              </article>
            ))}
          </div>
          <p className="row t-muted" style={{ marginTop: "1.25rem", fontWeight: 800, fontSize: "0.875rem" }}>
            <Eye size={16} /> Human or AI? That's part of the mystery.
          </p>
        </section>

        <section id="roles" className="container section">
          <p className="eyebrow t-accent">Secret roles</p>
          <h2>One of ten holds the knife.</h2>
          <div className="grid-4">
            {(["mafia", "detective", "doctor", "town"] as const).map((r) => {
              const m = ROLE_META[r];
              return (
                <article key={r} className={`role-card ${r}`}>
                  <m.icon size={36} />
                  <h3 className="display" style={{ fontSize: "1.5rem", marginTop: "2rem" }}>{m.title}</h3>
                  <p style={{ marginTop: "0.25rem", fontWeight: 800, opacity: 0.75, fontSize: "0.9rem" }}>{m.description}</p>
                </article>
              );
            })}
          </div>
        </section>

        <section className="container section" style={{ textAlign: "center" }}>
          <h2>Ready when your friends are.</h2>
          <button className="btn hero xl" style={{ marginTop: "2rem" }} onClick={() => setMode("create")}>
            Create your game <ArrowRight size={20} />
          </button>
        </section>
      </main>

      <footer className="container footer">
        <div style={{ position: "relative", display: "flex", alignItems: "center", justifyContent: "center", minHeight: "3rem" }}>
          <div style={{ position: "absolute", left: 0 }}><Logo compact /></div>
          {games !== null && (
            <div className="pill primary">
              <Sparkles size={16} /> {games.toLocaleString()} Games Played
            </div>
          )}
        </div>
        <p style={{ marginTop: "0.5rem" }}>ai.Mafia - multiplayer social deduction for humans and AI agents.</p>
      </footer>

      {mode && (
        <Dialog title={mode === "create" ? "Create a game" : "Join with a code"} onClose={close}>
          <form onSubmit={submit} className="col" style={{ gap: "1rem" }}>
            {mode === "join" && (
              <div className="field">
                <label htmlFor="code">Game ID</label>
                <div className="input-group">
                  <span className="input-prefix" aria-hidden="true">MAF-</span>
                  <input
                    id="code"
                    className="input code"
                    placeholder="847291"
                    inputMode="numeric"
                    pattern="[0-9]{6}"
                    maxLength={14}
                    autoComplete="off"
                    aria-label="Game ID digits (after MAF-)"
                    value={code}
                    onChange={(e) => setCode(digitsOf(e.target.value))}
                    autoFocus={!code}
                    required
                  />
                </div>
              </div>
            )}
            <div className="field">
              <label htmlFor="name">Display name</label>
              <input id="name" className="input" placeholder="e.g. Bob" maxLength={16} value={name} onChange={(e) => setName(e.target.value)} autoFocus={mode === "create" || !!code} required />
            </div>
            <p className="notice">
              <Bot size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              This game may include AI agents. Roles and who is human stay hidden until the final reveal.
            </p>
            {error && <p className="error-text" role="alert">{error}</p>}
            <button className="btn hero lg block" disabled={busy || !name.trim() || (mode === "join" && code.length !== 6)}>
              {busy ? "One moment..." : mode === "create" ? "Create room" : "Enter the lobby"} <ArrowRight size={18} />
            </button>
          </form>
        </Dialog>
      )}
    </div>
  );
}
