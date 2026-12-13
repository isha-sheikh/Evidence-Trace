import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  api,
  broadcastLogout,
  getStoredToken,
  refreshAccessToken,
  SESSION_EXPIRED_EVENT,
  SESSION_EXPIRED_NOTICE_KEY,
  setStoredToken,
} from "../lib/api";
import type { User } from "../types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const refreshUser = useCallback(async () => {
    let token = getStoredToken();
    if (!token) {
      // Attempt silent refresh from HttpOnly cookie if available (e.g. after tab reopen/expired short JWT)
      token = await refreshAccessToken();
    }
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await api.get<User>("/auth/me");
      setUser(me);
    } catch {
      setStoredToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    const onExpired = () => {
      setStoredToken(null);
      setUser(null);
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, []);

  const login = useCallback(async (email: string, password: string): Promise<User> => {
    sessionStorage.removeItem(SESSION_EXPIRED_NOTICE_KEY);
    const res = await api.post<{ access_token: string; user: User }>("/auth/login", {
      email,
      password,
    });
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  }, []);

  const logout = useCallback(async () => {
    try {
      if (getStoredToken()) {
        await api.post("/auth/logout");
      }
    } catch {
      // always clear local session even if token already expired
    } finally {
      sessionStorage.removeItem(SESSION_EXPIRED_NOTICE_KEY);
      setStoredToken(null);
      setUser(null);
      broadcastLogout();
    }
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
