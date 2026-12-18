import { createContext, useContext, useEffect, useState } from "react";

const THEME_KEY = "flowpilot.theme";

type ThemeCtx = { light: boolean; toggleTheme: () => void };
const Ctx = createContext<ThemeCtx>({ light: false, toggleTheme: () => {} });

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [light, setLight] = useState(() => {
    try {
      return localStorage.getItem(THEME_KEY) === "light";
    } catch {
      return false;
    }
  });
  useEffect(() => {
    try {
      localStorage.setItem(THEME_KEY, light ? "light" : "dark");
    } catch {
      /* storage unavailable: theme just won't persist */
    }
  }, [light]);
  return (
    <Ctx.Provider value={{ light, toggleTheme: () => setLight((v) => !v) }}>
      <div data-theme={light ? "light" : "dark"}>{children}</div>
    </Ctx.Provider>
  );
}

export const useTheme = () => useContext(Ctx);
