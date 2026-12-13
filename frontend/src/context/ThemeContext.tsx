import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useAuth } from "./AuthContext";
import { api } from "../lib/api";

export type ThemeMode = "light" | "dark";

const THEME_STORAGE_KEY = "evidencetrace_theme";
const THEME_EXPLICIT_KEY = "evidencetrace_theme_v2_chosen";

interface ThemeContextValue {
  theme: ThemeMode;
  setTheme: (next: ThemeMode) => Promise<void>;
  toggleTheme: () => Promise<void>;
}

const ThemeContext = createContext<ThemeContextValue | undefined>(undefined);

function applyDocumentTheme(mode: ThemeMode) {
  const root = document.documentElement;
  root.classList.remove("dark", "light");
  root.classList.add(mode);
}

function getInitialTheme(): ThemeMode {
  try {
    const explicit = localStorage.getItem(THEME_EXPLICIT_KEY);
    if (explicit) {
      const saved = localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "light" || saved === "dark") return saved;
    }
  } catch {
    // ignore storage errors
  }
  return "light";
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const { user, refreshUser } = useAuth();
  const [theme, setThemeState] = useState<ThemeMode>(getInitialTheme);

  useEffect(() => {
    applyDocumentTheme(theme);
  }, [theme]);

  useEffect(() => {
    let explicit = false;
    try {
      explicit = Boolean(localStorage.getItem(THEME_EXPLICIT_KEY));
    } catch {
      explicit = false;
    }
    if (explicit && (user?.theme_preference === "light" || user?.theme_preference === "dark")) {
      setThemeState(user.theme_preference);
      try {
        localStorage.setItem(THEME_STORAGE_KEY, user.theme_preference);
      } catch {
        // ignore
      }
      applyDocumentTheme(user.theme_preference);
    }
  }, [user?.theme_preference]);

  const setTheme = useCallback(
    async (next: ThemeMode) => {
      setThemeState(next);
      applyDocumentTheme(next);
      try {
        localStorage.setItem(THEME_STORAGE_KEY, next);
        localStorage.setItem(THEME_EXPLICIT_KEY, "1");
      } catch {
        // ignore
      }
      if (user) {
        try {
          await api.patch("/auth/me", { theme_preference: next });
          await refreshUser();
        } catch {
          // Local preference remains applied even if network transient occurs
        }
      }
    },
    [user, refreshUser]
  );

  const toggleTheme = useCallback(async () => {
    await setTheme(theme === "dark" ? "light" : "dark");
  }, [theme, setTheme]);

  return (
    <ThemeContext.Provider value={{ theme, setTheme, toggleTheme }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
}
