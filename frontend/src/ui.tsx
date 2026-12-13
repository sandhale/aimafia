import { Drama, Search, ShieldPlus, Users, Skull, Sparkles, X } from "lucide-react";
import type { ReactNode } from "react";
import type { Role } from "./types";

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
        <Drama size={24} strokeWidth={2.5} />
        <Sparkles className="spark" size={18} />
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
  return (
    <span
      className={`avatar tone-${tone % 10} ${size === "md" ? "" : size} ${alive ? "" : "dead"}`}
      aria-label={`${name}${alive ? "" : ", eliminated"}`}
    >
      {alive ? initials(name) : <Skull size={size === "lg" ? 26 : 16} />}
    </span>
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
