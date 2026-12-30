import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, ApiError, tokenStore } from "./api";
import type { Role, User } from "./types";

const RANK: Record<Role, number> = { viewer: 0, editor: 1, admin: 2 };

interface AuthState {
  user: User | null;
  ready: boolean;
  offline: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  setSession: (token: string, user: User) => void;
  can: (role: Role) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [offline, setOffline] = useState(false);
  const qc = useQueryClient();

  const logout = useCallback(() => {
    tokenStore.clear();
    setUser(null);
    qc.clear();
  }, [qc]);

  useEffect(() => {
    if (!tokenStore.get()) {
      setReady(true);
      return;
    }
    let stopped = false;
    let timer = 0;
    // A server that is still starting up is not a reason to log out: keep the session and try again.
    const check = () =>
      api<User>("/api/v1/auth/me")
        .then((u) => {
          if (stopped) return;
          setUser(u);
          setOffline(false);
          setReady(true);
        })
        .catch((error) => {
          if (stopped) return;
          if (error instanceof ApiError && error.status >= 400 && error.status < 500) {
            tokenStore.clear();
            setOffline(false);
            setReady(true);
          } else {
            setOffline(true);
            timer = window.setTimeout(check, 4000);
          }
        });
    void check();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    const onLogout = () => {
      setUser(null);
      qc.clear(); // the next person to log in must not see this one's data
    };
    window.addEventListener("hf:logout", onLogout);
    return () => window.removeEventListener("hf:logout", onLogout);
  }, [qc]);

  const setSession = useCallback((token: string, u: User) => {
    tokenStore.set(token);
    setUser(u);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const r = await api<{ token: string; user: User }>("/api/v1/auth/login", { method: "POST", body: { email, password } });
    setSession(r.token, r.user);
  }, [setSession]);

  const can = useCallback((role: Role) => !!user && RANK[user.role] >= RANK[role], [user]);

  return <AuthContext.Provider value={{ user, ready, offline, login, logout, setSession, can }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
