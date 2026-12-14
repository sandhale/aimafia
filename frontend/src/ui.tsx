import { Eye, Power, Search, ShieldPlus, Users, Skull, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { Role } from "./types";

/**
 * Optional artwork, served from frontend/public (copied to dist on build).
 *  - Hero banner on the welcome page: /hero.png (the whole banner, text included, is part of the image).
 *  - Player portraits: /avatars/avatar-0 ... avatar-9 (.webp, .jpg or .png), one per colour slot.
 * Portraits are keyed by colour slot, never by name or human/AI status, so they can't leak who is an AI.
 * Missing files fall back to the coloured initials tile.
 */
const PORTRAIT_EXTS = ["webp", "jpg", "png"];
const portraitCache = new Map<number, number>(); // slot -> index into PORTRAIT_EXTS, -1 = none available

export const ROLE_META: Record<
  Role,
  { title: string; team: string; description: string; action: string; icon: typeof Skull; short: string }
> = {
  mafia: {
    title: "The Mafia",
    short: "Mafia",
    team: "Mafia team",
    description: "Blend in, misdirect the town, and stay hidden until the end.",
    action: "Choose one player to eliminate each night.",
    icon: Skull,
  },
  detective: {
    title: "The Detective",
    short: "Detective",
    team: "Town team",
    description: "Follow the clues, ask smart questions, and expose the Mafia.",
    action: "Investigate one player's secret role each night.",
    icon: Search,
  },
  doctor: {
    title: "The Doctor",
    short: "Doctor",
    team: "Town team",
    description: "Read the room and protect the players who need you most.",
    action: "Protect one player from the Mafia each night.",
    icon: ShieldPlus,
  },
  town: {
    title: "Townsperson",
    short: "Town",
    team: "Town team",
    description: "Compare stories, spot contradictions, and vote wisely.",
    action: "Rest at night and use your vote during the day.",
    icon: Users,
  },
};

export const CREW = [
  { name: "Alex", personality: "Aggressive", tone: 0, text: "Frequently accuses others" },
  { name: "Sophia", personality: "Analytical", tone: 1, text: "Looks for contradictions" },
  { name: "Jordan", personality: "Defensive", tone: 2, text: "Challenges accusations" },
  { name: "Emma", personality: "Quiet", tone: 3, text: "Observes conversations" },
  { name: "Noah", personality: "Persuasive", tone: 4, text: "Influences group decisions" },
  { name: "Olivia", personality: "Reactive", tone: 5, text: "Responds strongly" },
  { name: "Liam", personality: "Strategic", tone: 6, text: "Builds alliances" },
  { name: "Ava", personality: "Skeptical", tone: 7, text: "Questions everyone's motives" },
  { name: "Ethan", personality: "Unpredictable", tone: 8, text: "Occasionally changes opinions" },
];

export const EMOJIS = ["💀", "🤔", "👀", "😂", "😬", "🔥", "🕵️", "🩺", "🤝", "😅", "😏", "🙌", "👍", "👎", "😱", "🤫"];

export function initials(name: string) {
  return name
    .split(/\s+/)
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
}

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="logo" aria-label="ai.Mafia home">
      <span className="logo-mark">
        <Eye size={24} strokeWidth={2.5} />
        {/* magnifier: lens straddles the tile's top edge, long handle points down and to the right */}
        <svg className="spark" viewBox="0 0 44 44" aria-hidden="true">
          <circle cx="30" cy="1" r="5.5" />
          <line x1="33.9" y1="4.9" x2="41" y2="12" />
        </svg>
      </span>
      {!compact && (
        <span className="logo-text">
          <span>ai.</span>Mafia
        </span>
      )}
    </div>
  );
}

export function Avatar({
  name,
  tone,
  alive = true,
  size = "md",
}: {
  name: string;
  tone: number;
  alive?: boolean;
  size?: "sm" | "md" | "lg";
}) {
  const slot = tone % 10;
  const [extIdx, setExtIdx] = useState(portraitCache.get(slot) ?? 0);
  const [loaded, setLoaded] = useState(false);
  const hasPortrait = extIdx >= 0 && extIdx < PORTRAIT_EXTS.length;
  return (
    <span
      className={`avatar tone-${slot} ${size === "md" ? "" : size} ${alive ? "" : "dead"} ${loaded ? "has-img" : ""}`}
      aria-label={`${name}${alive ? "" : ", eliminated"}`}
    >
      {hasPortrait && (
        <img
          className="avatar-img"
          src={`/avatars/avatar-${slot}.${PORTRAIT_EXTS[extIdx]}`}
          alt=""
          draggable={false}
          onLoad={() => {
            portraitCache.set(slot, extIdx);
            setLoaded(true);
          }}
          onError={() => {
            const next = extIdx + 1 < PORTRAIT_EXTS.length ? extIdx + 1 : -1;
            if (next < 0) portraitCache.set(slot, -1);
            setExtIdx(next);
          }}
        />
      )}
      {!loaded && (alive ? initials(name) : <Skull size={size === "lg" ? 26 : 16} />)}
    </span>
  );
}

/** Host-only button that ends the game for everyone and sends all players back to the home page. */
export function StopGameButton({ send, block = true }: { send: (p: Record<string, unknown>) => void; block?: boolean }) {
  const [confirm, setConfirm] = useState(false);
  return (
    <>
      <button className={`btn danger ${block ? "block" : ""}`} onClick={() => setConfirm(true)}>
        <Power size={16} /> Stop to Restart the Game
      </button>
      {confirm &&
        createPortal(
          <Dialog title="Stop the game?" onClose={() => setConfirm(false)}>
            <p className="t-muted" style={{ fontWeight: 700, fontSize: "0.9rem" }}>
              This ends the game for everyone and sends all players back to the home page. Progress in this game is lost.
            </p>
            <div className="col" style={{ gap: "0.6rem", marginTop: "1.25rem" }}>
              <button className="btn coral lg block" onClick={() => send({ type: "stop" })}>
                <Power size={16} /> Stop to Restart the Game
              </button>
              <button className="btn night lg block" onClick={() => setConfirm(false)}>Keep playing</button>
            </div>
          </Dialog>,
          document.body,
        )}
    </>
  );
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()} role="dialog" aria-modal="true">
      <div className="dialog">
        <button className="icon-btn" style={{ position: "absolute", right: "1rem", top: "1rem" }} onClick={onClose} aria-label="Close">
          <X size={18} />
        </button>
        <h3>{title}</h3>
        <div style={{ marginTop: "1.25rem" }}>{children}</div>
      </div>
    </div>
  );
}
