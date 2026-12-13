import { useCallback, useEffect, useRef, useState } from "react";
import type { GameState, Session } from "./types";

export type Conn = "connecting" | "open" | "closed";

const NO_WS_MSG =
  "Could not open a live connection to the game server. Make sure the backend is running with WebSocket support (pip install -r backend/requirements.txt) and try again.";

/** Live game connection with automatic reconnect (private token = reconnect right). */
export function useGame(session: Session | null, onRejected: (reason?: string) => void) {
  const [state, setState] = useState<GameState | null>(null);
  const [conn, setConn] = useState<Conn>("closed");
  const [error, setError] = useState<string | null>(null);
  const [clockOffset, setClockOffset] = useState(0);
  const wsRef = useRef<WebSocket | null>(null);
  const rejected = useRef(onRejected);
  rejected.current = onRejected;

  useEffect(() => {
    if (!session) {
      setState(null);
      setConn("closed");
      return;
    }
    let stopped = false;
    let retry: number | undefined;
    let attempts = 0;

    const connect = () => {
      if (stopped) return;
      setConn("connecting");
      const proto = location.protocol === "https:" ? "wss" : "ws";
      const url = `${proto}://${location.host}/ws/${session.gameId}?pid=${session.playerId}&token=${encodeURIComponent(
        session.token,
      )}`;
      const ws = new WebSocket(url);
      wsRef.current = ws;
      let opened = false;

      ws.onopen = () => {
        opened = true;
        attempts = 0;
        setConn("open");
      };
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type === "state") {
          setClockOffset(msg.state.serverNow - Date.now());
          setState(msg.state);
        } else if (msg.type === "error") {
          setError(msg.message);
        } else if (msg.type === "stopped") {
          // the host closed the game: leave right away and don't try to reconnect
          stopped = true;
          window.clearTimeout(retry);
          ws.close();
          rejected.current(msg.message);
        }
      };
      ws.onclose = (ev) => {
        if (stopped) return;
        setConn("closed");
        if (ev.code === 4401 || (!opened && attempts >= 3)) {
          rejected.current(ev.code === 4401 ? undefined : NO_WS_MSG);
          return;
        }
        attempts += 1;
        retry = window.setTimeout(connect, Math.min(1000 * attempts, 4000));
      };
    };
    connect();
    return () => {
      stopped = true;
      window.clearTimeout(retry);
      wsRef.current?.close();
    };
  }, [session?.gameId, session?.playerId, session?.token]); // eslint-disable-line react-hooks/exhaustive-deps

  const send = useCallback((payload: Record<string, unknown>) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
  }, []);

  const clearError = useCallback(() => setError(null), []);
  return { state, conn, error, clearError, send, clockOffset };
}

/** Seconds remaining until `deadline` (server epoch ms), corrected for clock skew. */
export function useCountdown(deadline: number | null, clockOffset: number) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(id);
  }, []);
  if (!deadline) return null;
  return Math.max(0, Math.ceil((deadline - (now + clockOffset)) / 1000));
}

export function fmtTime(s: number | null) {
  if (s === null) return "--:--";
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}
