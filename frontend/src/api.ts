import type { Session } from "./types";

const KEY = "mafia-ai-session";

export function loadSession(): Session | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

export function saveSession(s: Session) {
  localStorage.setItem(KEY, JSON.stringify(s));
}

export function clearSession() {
  localStorage.removeItem(KEY);
}

async function post(path: string, body: unknown) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail ?? "Something went wrong. Please try again.");
  return data as { gameId: string; playerId: string; token: string };
}

export async function getGameCount(): Promise<number> {
  const res = await fetch("/api/stats");
  if (!res.ok) throw new Error("Could not load stats.");
  return ((await res.json()) as { games: number }).games;
}

export async function createGame(name: string): Promise<Session> {
  const r = await post("/api/games", { name });
  return { ...r, name };
}

export async function joinGame(gameId: string, name: string): Promise<Session> {
  const r = await post(`/api/games/${encodeURIComponent(gameId.trim().toUpperCase())}/join`, { name });
  return { ...r, name };
}
