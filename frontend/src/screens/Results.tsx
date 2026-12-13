import { ArrowLeft, Bot, RotateCcw, Skull, Sparkles, Trophy, User } from "lucide-react";
import type { GameState } from "../types";
import { Avatar, Logo, ROLE_META } from "../ui";

export default function Results({ state, onPlayAgain, onHome }: { state: GameState; onPlayAgain: () => void; onHome: () => void }) {
  const r = state.result!;
  const mafia = r.players.find((p) => p.id === r.mafiaId)!;
  const townWon = r.winner === "town";
  const out = r.eliminated.length;
  const youWon = (state.you.role === "mafia") === !townWon;

  return (
    <div className="shell">
      <header className="container topbar">
        <Logo />
        <button className="btn ghost" onClick={onHome}><ArrowLeft size={16} /> Home</button>
      </header>
      <main className="container" style={{ maxWidth: "75rem", paddingBottom: "4rem" }}>
        <section className={`results-hero ${r.winner}`}>
          <Sparkles className="twinkle" size={22} style={{ left: "9%", top: "14%" }} />
          <Sparkles className="twinkle" size={16} style={{ right: "12%", top: "22%", animationDelay: "0.9s" }} />
          <p className="pill primary" style={{ margin: "0 auto" }}>Case closed · {r.rounds} {r.rounds === 1 ? "round" : "rounds"}</p>
          <div style={{ marginTop: "1.25rem" }}>{townWon ? <Trophy size={56} className="t-primary" /> : <Skull size={56} className="t-accent" />}</div>
          <h1 className="display" style={{ fontSize: "clamp(2.4rem, 7vw, 4.5rem)", lineHeight: 1, marginTop: "0.75rem" }}>
            {townWon ? "Town wins!" : "The Mafia wins!"}
          </h1>
          <p className="lead" style={{ margin: "1rem auto 0" }}>
            {townWon ? "The Mafia was caught before the city fell silent." : "The Mafia survived until it matched the town in numbers."}{" "}
            <strong style={{ color: youWon ? "var(--primary)" : "var(--accent)" }}>{youWon ? "You won!" : "Not your night."}</strong>
          </p>
          <div className="raised row" style={{ display: "inline-flex", gap: "1rem", padding: "0.8rem 1.25rem", marginTop: "1.5rem", textAlign: "left" }}>
            <Avatar name={mafia.name} tone={mafia.tone} size="lg" />
            <div>
              <p className="eyebrow t-muted">The Mafia was</p>
              <p className="display" style={{ fontSize: "1.6rem" }}>{mafia.name}</p>
            </div>
          </div>
        </section>

        <section className="panel" style={{ padding: "1.75rem", marginTop: "1.5rem" }}>
          <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end", flexWrap: "wrap", gap: "1rem" }}>
            <div>
              <p className="eyebrow t-primary">No more secrets</p>
              <h2 className="display" style={{ fontSize: "2rem", marginTop: "0.4rem" }}>Every role, revealed.</h2>
            </div>
            <p className="t-muted" style={{ fontWeight: 800 }}>{out} {out === 1 ? "player" : "players"} eliminated</p>
          </div>
          <div className="reveal-grid">
            {r.players.map((p) => {
              const m = ROLE_META[p.role];
              return (
                <article key={p.id} className="raised" style={{ padding: "1rem", textAlign: "center" }}>
                  <Avatar name={p.name} tone={p.tone} alive={p.alive} size="lg" />
                  <h3 className="display truncate" style={{ fontSize: "1.1rem", marginTop: "0.6rem" }}>{p.name}{p.id === state.you.id ? " (You)" : ""}</h3>
                  <span className={`chip ${p.role}`} style={{ marginTop: "0.5rem" }}><m.icon size={12} /> {m.short}</span>
                  <p className="t-muted row" style={{ justifyContent: "center", fontSize: "0.72rem", fontWeight: 800, marginTop: "0.5rem", gap: "0.3rem" }}>
                    {p.isHuman ? <><User size={12} /> Human</> : <><Bot size={12} /> AI agent</>}
                  </p>
                  <p className="t-muted" style={{ fontSize: "0.7rem", fontWeight: 700, marginTop: "0.2rem" }}>
                    {p.alive ? "Survived" : p.diedBy === "vote" ? `Voted out · Day ${p.diedRound}` : `Killed · Night ${p.diedRound}`}
                  </p>
                </article>
              );
            })}
          </div>
          <div className="row" style={{ gap: "1rem", marginTop: "1.5rem", flexWrap: "wrap" }}>
            <div className="stat"><p className="eyebrow t-muted">Rounds played</p><p className="display" style={{ fontSize: "1.8rem" }}>{r.rounds}</p></div>
            <div className="stat"><p className="eyebrow t-muted">Players eliminated</p><p className="display" style={{ fontSize: "1.8rem" }}>{out}</p></div>
            <div className="stat"><p className="eyebrow t-muted">Humans / AI</p><p className="display" style={{ fontSize: "1.8rem" }}>{r.players.filter((p) => p.isHuman).length} / {r.players.filter((p) => !p.isHuman).length}</p></div>
          </div>
        </section>

        <div className="row" style={{ justifyContent: "center", gap: "1rem", marginTop: "2rem", flexWrap: "wrap" }}>
          <button className="btn hero xl" onClick={onPlayAgain}><RotateCcw size={18} /> Play again</button>
          <button className="btn night xl" onClick={onHome}><ArrowLeft size={18} /> Back to home</button>
        </div>
      </main>
    </div>
  );
}
