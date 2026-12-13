export type Role = "mafia" | "detective" | "doctor" | "town";
export type PhaseName = "lobby" | "role_reveal" | "day" | "voting" | "night" | "ended";

export interface PlayerView {
  id: string;
  name: string;
  tone: number;
  alive: boolean;
  isHost: boolean;
  isYou: boolean;
  // lobby only
  type?: "human" | "ai";
  status?: "ready" | "away" | "pending";
  personality?: string;
}

export interface ChatMessage {
  id: number;
  authorId: string | null;
  text: string;
  ts: number;
  kind: "chat" | "system" | "announce";
  round: number;
}

export interface NotebookEntry {
  round: number;
  targetId: string;
  isMafia: boolean;
}

export interface ResultPlayer {
  id: string;
  name: string;
  tone: number;
  role: Role;
  isHuman: boolean;
  alive: boolean;
  diedRound: number | null;
  diedBy: "vote" | "night" | null;
}

export interface GameState {
  gameId: string;
  phase: PhaseName;
  round: number;
  hostId: string;
  deadline: number | null;
  phaseStarted: number;
  serverNow: number;
  players: PlayerView[];
  you: {
    id: string;
    name: string;
    alive: boolean;
    isHost: boolean;
    role: Role | null;
    ackRole: boolean;
    readyToVote: boolean;
    vote: string | null;
    nightTarget: string | null;
    nightActed: boolean;
    notebook: NotebookEntry[];
  };
  group: ChatMessage[];
  dms: Record<string, ChatMessage[]>;
  votes: Record<string, string>;
  voteHistory: { round: number; votes: Record<string, string>; eliminated: string | null }[];
  readyCount: number;
  humansAlive: number;
  totalSeats: number;
  result: null | {
    winner: "town" | "mafia";
    mafiaId: string;
    rounds: number;
    players: ResultPlayer[];
    eliminated: string[];
  };
}

export interface Session {
  gameId: string;
  playerId: string;
  token: string;
  name: string;
}
