import { ArrowLeft, ArrowRight, Bot, Check, Copy, Crown, Lock, Plus, Share2, Sparkles, Trash2, UserPlus } from "lucide-react";
import { useState } from "react";
import type { GameState } from "../types";
import { Avatar, Logo, StopGameButton } from "../ui";

const LABEL: Record<string, string> = {
  aggressive: "Aggressive", analytical: "Analytical", defensive: "Defensive", quiet: "Quiet", persuasive: "Persuasive",
  reactive: "Reactive", strategic: "Strategic", skeptical: "Skeptical", unpredictable: "Unpredictable",
};

export default function Lobby({ state, send, onLeave }: { state: GameState; send: (p: Record<string, unknown>) => void; onLeave: () => void }) {
  const [copied, setCopied] = useState<"" | "code" | "invite">("");
  const isHost = state.you.isHost;
  const full = state.players.length === state.totalSeats;
  const hasAi = state.players.some((p) => p.type === "ai");
  const humans = state.players.filter((p) => p.type === "human").length;
  const open = state.totalSeats - state.players.length;
  const inviteUrl = `${location.origin}/?join=${state.gameId}`;

  async function copy(kind: "code" | "invite") {
    const text = kind === "code" ? state.gameId : `Join my ai.Mafia game! Code: ${state.gameId}\n${inviteUrl}`;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      /* clipboard unavailable (insecure context) - show feedback anyway */
    }
    setCopied(kind);
    window.setTimeout(() => setCopied(""), 1600);
  }

  async function share() {
    if (navigator.share) {
      try {
        await navigator.share({ title: "ai.Mafia", text: `Join my ai.Mafia game! Code: ${state.gameId}`, url: inviteUrl });
        return;
      } catch {
        /* cancelled */
      }
    }
    copy("invite");
  }

  return (
    <div className="shell">
      <header className="container topbar">
        <Logo />
        <button className="btn ghost" onClick={onLeave}><ArrowLeft size={16} /> Leave room</button>
      </header>

      <main className="container">
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", alignItems: "flex-end", gap: "1.5rem" }}>
          <div>
            <div className="pill primary" style={{ marginBottom: "1rem" }}>
              <span className="dot pulse" style={{ background: "var(--primary)" }} /> Game lobby
            </div>
            <h1 className="display" style={{ fontSize: "clamp(2.2rem, 5vw, 3.5rem)", lineHeight: 1 }}>Gather your crew.</h1>
            <p className="lead" style={{ marginTop: "0.75rem", fontSize: "1rem" }}>
              Share the code with friends, then fill the empty seats with AI agents. The host starts the mystery.
            </p>
          </div>
          <div className="panel" style={{ padding: "1rem 1.25rem" }}>
            <p className="eyebrow t-muted">Room code</p>
            <div className="code-box" style={{ marginTop: "0.25rem" }}>
              <span className="mono t-primary" style={{ fontSize: "1.5rem", fontWeight: 900, letterSpacing: "0.12em" }}>{state.gameId}</span>
              <button className="btn night sm" onClick={() => copy("code")}>
                {copied === "code" ? <Check size={14} /> : <Copy size={14} />} {copied === "code" ? "Copied" : "Copy"}
              </button>
            </div>
          </div>
        </div>

        <div className="lobby-grid">
          <section className="panel" style={{ padding: "1.5rem" }} aria-labelledby="players-title">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h2 id="players-title" className="display" style={{ fontSize: "1.4rem" }}>Players</h2>
              <p className="t-muted" style={{ fontWeight: 800, fontSize: "0.875rem" }}>{state.players.length}/{state.totalSeats} seats filled</p>
            </div>
            <div className="seats">
              {state.players.map((p) => (
                <article key={p.id} className="raised seat">
                  {p.isHost && <span className="host-badge"><Crown size={10} style={{ display: "inline", marginRight: 2 }} />Host</span>}
                  <Avatar name={p.name} tone={p.tone} size="lg" />
                  <p className="display truncate" style={{ fontSize: "1.1rem", maxWidth: "100%" }}>
                    {p.name}{p.isYou && <span className="t-primary" style={{ fontSize: "0.75rem" }}> (You)</span>}
                  </p>
                  <p className="t-muted row" style={{ fontSize: "0.72rem", fontWeight: 800, justifyContent: "center" }}>
                    {p.type === "human" ? (
                      <>
                        <span className={`dot ${p.status === "ready" ? "" : "off"}`} /> Friend · {p.status === "ready" ? "Ready" : "Away"}
                      </>
                    ) : (
                      <>
                        <Bot size={12} /> AI · {LABEL[p.personality ?? ""] ?? "Agent"}
                      </>
                    )}
                  </p>
                </article>
              ))}
              {Array.from({ length: open }).map((_, i) => (
                <article key={`open-${i}`} className="raised seat open">
                  <span className="avatar" style={{ background: "var(--muted)", boxShadow: "none", color: "var(--muted-foreground)" }}><Plus size={20} /></span>
                  <span style={{ fontWeight: 800, fontSize: "0.875rem" }}>Open seat</span>
                  <span style={{ fontSize: "0.75rem" }}>Add a friend or AI rival</span>
                </article>
              ))}
            </div>
            <p className="notice" style={{ marginTop: "1.25rem" }}>
              <Sparkles size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              Human or AI? That's part of the mystery. Once the game starts, nobody can tell - and the roster is locked.
            </p>
          </section>

          <aside className="col" style={{ gap: "1rem" }}>
            <div className="panel col" style={{ padding: "1.25rem", gap: "0.75rem" }}>
              <h3 className="display" style={{ fontSize: "1.2rem" }}>Invite friends</h3>
              <p className="t-muted" style={{ fontSize: "0.85rem", fontWeight: 700 }}>
                Send the code by WhatsApp, text or email. They pick "Join with code" on the home page.
              </p>
              <div className="row" style={{ gap: "0.5rem" }}>
                <button className="btn night grow" onClick={() => copy("invite")}>
                  {copied === "invite" ? <Check size={16} /> : <Copy size={16} />} {copied === "invite" ? "Copied" : "Copy invite"}
                </button>
                <button className="btn night grow" onClick={share}><Share2 size={16} /> Share code</button>
              </div>
            </div>

            {isHost ? (
              <div className="panel col" style={{ padding: "1.25rem", gap: "0.75rem" }}>
                <h3 className="display" style={{ fontSize: "1.2rem" }}>Host controls</h3>
                <button className="btn sky lg block" onClick={() => send({ type: "invite_ai" })} disabled={full}>
                  <Bot size={18} /> {full ? "All seats filled" : `Invite AI agents (+${open})`}
                </button>
                {hasAi && (
                  <button className="btn ghost block" onClick={() => send({ type: "clear_ai" })}>
                    <Trash2 size={16} /> Remove AI so more friends can join
                  </button>
                )}
                <ul className="col" style={{ gap: "0.6rem", listStyle: "none", fontSize: "0.85rem", fontWeight: 800, marginTop: "0.25rem" }}>
                  <li className="row" style={{ gap: "0.75rem" }}><span className="check done"><Check size={14} /></span> Room created</li>
                  <li className="row" style={{ gap: "0.75rem" }}><span className={`check ${full ? "done" : ""}`}>{full ? <Check size={14} /> : <UserPlus size={12} />}</span> Ten players locked in</li>
                  <li className="row" style={{ gap: "0.75rem" }}><span className="check"><Lock size={12} /></span> Secret roles assigned</li>
                </ul>
                <button className="btn hero xl block" disabled={!full} onClick={() => send({ type: "start" })}>
                  Start the mystery <ArrowRight size={20} />
                </button>
                {!full && <p className="t-muted" style={{ fontSize: "0.75rem", textAlign: "center", fontWeight: 700 }}>Fill all {state.totalSeats} seats to start ({humans} human{humans === 1 ? "" : "s"} so far).</p>}
                <StopGameButton send={send} />
              </div>
            ) : (
              <div className="panel col" style={{ padding: "1.25rem", gap: "0.5rem", textAlign: "center" }}>
                <span className="dot pulse" style={{ margin: "0 auto" }} />
                <h3 className="display" style={{ fontSize: "1.2rem" }}>Waiting for the host</h3>
                <p className="t-muted" style={{ fontSize: "0.85rem", fontWeight: 700 }}>
                  {full ? "All seats are filled. The host can start any moment." : "The host is still gathering players."}
                </p>
              </div>
            )}
          </aside>
        </div>
      </main>
    </div>
  );
}
