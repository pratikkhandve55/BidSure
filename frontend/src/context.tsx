import {
  createContext,
  useContext,
  useCallback,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { useLocation } from "react-router-dom";
import { api, remember, saved } from "./api";
import type { Session, Workspace } from "./types";
interface Context {
  data: Workspace | null;
  mode: string;
  busy: boolean;
  error: string;
  refresh: () => Promise<void>;
  login: (s: Session) => Promise<void>;
  logout: () => Promise<void>;
  toast: (s: string) => void;
}
const C = createContext<Context>(null!);
export const useApp = () => useContext(C);
export function Provider({ children }: { children: ReactNode }) {
  const route = useLocation();
  const [data, set] = useState<Workspace | null>(null),
    [mode, setMode] = useState(""),
    [busy, loading] = useState(true),
    [error, err] = useState(""),
    [message, msg] = useState("");
  const refresh = useCallback(async () => {
    const x = await api<Workspace>("/workspace");
    set(x);
    err("");
  }, []);
  const login = useCallback(
    async (s: Session) => {
      remember(s);
      sessionStorage.removeItem("bidsure.signedout");
      await refresh();
    },
    [refresh],
  );
  const init = useCallback(async () => {
    loading(true);
    try {
      const health = await api<{ mode: string }>(
        "/health",
        "GET",
        undefined,
        false,
      );
      setMode(health.mode);
      if (saved()) await refresh();
      else if (
        health.mode === "demo" &&
        !sessionStorage.getItem("bidsure.signedout") &&
        !["/login", "/register", "/forgot", "/reset"].includes(
          location.pathname,
        )
      )
        await login(
          await api<Session>("/auth/demo/officer", "POST", undefined, false),
        );
      err("");
    } catch (e) {
      err((e as Error).message);
    } finally {
      loading(false);
    }
  }, [refresh, login]);
  useEffect(() => {
    // The standalone PAN/GST verifier calls its own API directly. Do not
    // initialize the procurement workspace API while this route is active.
    if (route.pathname === "/verify") {
      loading(false);
      err("");
      return;
    }
    void init();
    const expired = () => {
      set(null);
      sessionStorage.setItem("bidsure.signedout", "1");
    };
    window.addEventListener("session-ended", expired);
    return () => window.removeEventListener("session-ended", expired);
  }, [init, route.pathname]);
  useEffect(() => {
    if (!message) return;
    const t = setTimeout(() => msg(""), 4000);
    return () => clearTimeout(t);
  }, [message]);
  const logout = async () => {
    const s = saved();
    if (s)
      await api("/auth/logout", "POST", { refresh_token: s.refresh_token });
    remember(null);
    set(null);
    sessionStorage.setItem("bidsure.signedout", "1");
  };
  return (
    <C.Provider
      value={{
        data,
        mode,
        busy,
        error,
        refresh: data ? refresh : init,
        login,
        logout,
        toast: msg,
      }}
    >
      {children}
      {message && (
        <div className="toast" role="status">
          {message}
        </div>
      )}
    </C.Provider>
  );
}
