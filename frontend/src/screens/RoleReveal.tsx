import { ArrowRight, Eye, Lock, Sparkles } from "lucide-react";
import type { GameState } from "../types";
import { fmtTime, useCountdown } from "../useGame";
import { Logo, ROLE_META, StopGameButton } from "../ui";

export default function RoleReveal({ state, send, clockOffset }: { state: GameState; send: (p: Record<string, unknown>) => void; clockOffset: number }) {
  const role = state.you.role!;
  const meta = ROLE_META[role];
  const left = useCountdown(state.deadline, clockOffset);
  const Icon = meta.icon;

  return (
    <div className="shell reveal-wrap">
      <header className="container topbar">
        <Logo />
        <span className="row t-muted" style={{ fontWeight: 800, fontSize: "0.875rem" }}>
          <Lock size={16} className="t-primary" /> Only you can see this
        </span>
      </header>
      <main style={{ flex: 1, display: "grid", placeItems: "center", padding: "1rem 1.25rem 3rem", position: "relative" }}>
        <Sparkles className="twinkle" size={22} style={{ left: "12%", top: "18%" }} />
        <Sparkles className="twinkle" size={16} style={{ right: "14%", top: "30%", animationDelay: "0.8s" }} />
        <Sparkles className="twinkle" size={18} style={{ left: "20%", bottom: "20%", animationDelay: "1.5s" }} />
        <div style={{ width: "100%", maxWidth: "30rem", textAlign: "center" }}>
          <p className="eyebrow t-muted">{state.you.name}, your secret identity is...</p>
          <div className={`role-sheet ${role}`} style={{ marginTop: "1.5rem" }}>
            <div className="big-icon"><Icon size={48} /></div>
            <p className="eyebrow" style={{ marginTop: "1.75rem", opacity: 0.65, letterSpacing: "0.2em" }}>{meta.team}</p>
            <h1 className="display" style={{ fontSize: "clamp(2.2rem, 7vw, 3rem)", marginTop: "0.5rem" }}>{meta.title}</h1>
            <p style={{ marginTop: "1.25rem", fontSize: "1.1rem", fontWeight: 800, opacity: 0.85, lineHeight: 1.5 }}>{meta.description}</p>
            <p style={{ marginTop: "0.75rem", fontWeight: 900, opacity: 0.7, fontSize: "0.9rem" }}>{meta.action}</p>
            {role === "mafia" && (
              <p style={{ marginTop: "0.75rem", fontWeight: 800, fontSize: "0.85rem", opacity: 0.8 }}>
                At night, send 💀 in a private chat (or use the target list) to eliminate someone.
              </p>
            )}
          </div>
          {state.you.ackRole ? (
            <p className="t-muted row" style={{ marginTop: "1.75rem", justifyContent: "center", fontWeight: 800 }}>
              <span className="dot pulse" /> Waiting for the other players... {fmtTime(left)}
            </p>
          ) : (
            <button className="btn hero xl" style={{ marginTop: "1.75rem" }} onClick={() => send({ type: "ack_role" })}>
              Got it - enter the city <ArrowRight size={20} />
            </button>
          )}
          <p className="t-muted row" style={{ marginTop: "1rem", justifyContent: "center", fontSize: "0.8rem", fontWeight: 700 }}>
            <Eye size={14} /> AI agents may be among the players. You won't be told who.
          </p>
          {state.you.isHost && (
            <div style={{ marginTop: "1.5rem", display: "flex", justifyContent: "center" }}>
              <StopGameButton send={send} block={false} />
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
