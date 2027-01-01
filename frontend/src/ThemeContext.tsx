import React, { createContext, useContext, useMemo, useState } from "react";
import { colors } from "@/src/theme";
import { api } from "@/src/api";

export type CompanyTheme = {
  preset?: string;
  primary: string;
  secondary: string;
  background: string;
  text: string;
  button: string;
  font_family: string;
};

const DEFAULT: CompanyTheme = {
  preset: "ocean",
  primary: "#1A5F7A",
  secondary: "#3A7CA5",
  background: "#0E1420",
  text: "#EAECEF",
  button: "#1A5F7A",
  font_family: "System",
};

type Ctx = {
  theme: CompanyTheme;
  accent: string;
  buttonColor: string;
  fontFamily: string;
  setAccent: (c?: string) => void;
  refreshTheme: () => Promise<void>;
  applyTheme: (t: Partial<CompanyTheme>) => void;
};

const ThemeCtx = createContext<Ctx>({
  theme: DEFAULT,
  accent: DEFAULT.primary,
  buttonColor: DEFAULT.button,
  fontFamily: "System",
  setAccent: () => {},
  refreshTheme: async () => {},
  applyTheme: () => {},
});

export const useTheme = () => useContext(ThemeCtx);

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<CompanyTheme>(DEFAULT);

  const applyTheme = (partial: Partial<CompanyTheme>) => {
    setTheme((prev) => {
      const next = { ...prev, ...partial };
      (colors as any).brand = next.primary;
      (colors as any).button = next.button;
      (colors as any).surface = next.background;
      (colors as any).onSurface = next.text;
      return next;
    });
  };

  const refreshTheme = async () => {
    try {
      const r = await api.get("/company/theme");
      if (r?.theme) applyTheme(r.theme);
    } catch {
      /* offline / unauthenticated */
    }
  };

  const value = useMemo(
    () => ({
      theme,
      accent: theme.primary,
      buttonColor: theme.button,
      fontFamily: theme.font_family || "System",
      setAccent: (c?: string) => applyTheme({ primary: c || DEFAULT.primary }),
      refreshTheme,
      applyTheme,
    }),
    [theme],
  );

  return <ThemeCtx.Provider value={value}>{children}</ThemeCtx.Provider>;
}
