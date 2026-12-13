import { useEffect, useState } from "react";
import { clearSession, loadSession, saveSession } from "./api";
import Lobby from "./screens/Lobby";
import GameRoom from "./screens/GameRoom";
import Results from "./screens/Results";
import RoleReveal from "./screens/RoleReveal";
import Welcome from "./screens/Welcome";
import type { Session } from "./types";
import { useGame } from "./useGame";

function inviteCode() {
  return (new URLSearchParams(location.search).get("join") ?? "").toUpperCase();
}

export default function App() {
  const [session, setSession] = useState<Session | null>(() => loadSession());
  const [code] = useState(inviteCode);
  const [notice, setNotice] = useState<string | null>(null);

  const leave = () => {
    clearSession();
    setSession(null);
    history.replaceState(null, "", "/");
  };
  const rejected = (reason?: string) => {
    leave();
    if (reason) setNotice(reason);
  };
  const { state, conn, error, clearError, send, clockOffset } = useGame(session, rejected);

  const start = (s: Session) => {
    setNotice(null);
    saveSession(s);
    setSession(s);
    history.replaceState(null, "", "/");
  };

  useEffect(() => {
    if (!error) return;
    const t = window.setTimeout(clearError, 3500);
    return () => window.clearTimeout(t);
  }, [error, clearError]);

  let screen;
  if (!session) {
    screen = <Welcome initialCode={code} onSession={start} />;
  } else if (!state) {
    screen = (
      <div className="shell" style={{ display: "grid", placeItems: "center" }}>
        <p className="display" style={{ fontSize: "1.5rem" }}>
          <span className="pulse">Entering Midnight City...</span>
        </p>
      </div>
    );
  } else if (state.phase === "lobby") {
    screen = <Lobby state={state} send={send} onLeave={leave} />;
  } else if (state.phase === "role_reveal") {
    screen = <RoleReveal state={state} send={send} clockOffset={clockOffset} />;
  } else if (state.phase === "ended" && state.result) {
    screen = <Results state={state} onPlayAgain={leave} onHome={leave} />;
  } else {
    screen = <GameRoom state={state} send={send} clockOffset={clockOffset} />;
  }

  return (
    <>
      {session && state && conn !== "open" && <div className="conn-bar">Reconnecting to the game...</div>}
      {screen}
      {notice && !session && (
        <div className="toast" role="alert" onClick={() => setNotice(null)}>
          {notice}
        </div>
      )}
      {error && (
        <div className="toast" role="alert">
          {error}
        </div>
      )}
    </>
  );
}
