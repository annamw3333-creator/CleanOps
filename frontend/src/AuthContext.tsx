import React, { createContext, useContext, useEffect, useState, useCallback, useRef } from "react";
import { Platform } from "react-native";
import * as WebBrowser from "expo-web-browser";
import * as Linking from "expo-linking";
import { api, setToken, clearToken, getToken, getGuestFlag, setGuestFlag, clearGuestFlag, onPasswordChangeRequired } from "@/src/api";
import { useTheme } from "@/src/ThemeContext";

type User = {
  user_id: string;
  email: string;
  name: string;
  role: "cleaner" | "company_owner" | "client" | "owner_cleaner" | "admin";
  tier?: "free" | "founding" | "professional" | "enterprise";
  account_origin?: "independent" | "employer";
  employer_id?: string;
  ads_enabled?: boolean;
  avatar?: string;
  phone?: string;
  bio?: string;
  qualifications?: string[];
  hourly_rate?: number;
  auto_accept?: boolean;
  experience_summary?: string;
  portfolio?: string[];
  availability?: string[];
  availability_schedule?: any;
  profile_complete?: boolean;
  completed_count?: number;
  theme_accent?: string;
  company_color?: string;
  company_name?: string;
  company_logo?: string;
  /** True while the account still uses a temporary password and must change it. */
  must_change_password?: boolean;
};

type AuthCtx = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User | undefined>;
  register: (email: string, password: string, name: string, role: string, extra?: { country?: string; timezone?: string; company_name?: string }) => Promise<void>;
  loginWithGoogle: (role?: string) => Promise<void>;
  loginAsGuest: () => Promise<void>;
  isGuest: boolean;
  guestEnabled: boolean;
  oauthEnabled: boolean;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  setUser: (u: User) => void;
  /** Change the signed-in user's password (also completes a forced first-login change). */
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
};

const Ctx = createContext<AuthCtx | null>(null);
export const useAuth = (): AuthCtx => {
  const v = useContext(Ctx);
  if (!v) {
    // Safe stub prevents white-screen if a child mounts outside the provider during web hydration.
    return {
      user: null,
      loading: true,
      login: async () => undefined,
      register: async () => {},
      loginWithGoogle: async () => {},
      loginAsGuest: async () => {},
      changePassword: async () => {},
      isGuest: false,
      guestEnabled: false,
      oauthEnabled: false,
      logout: async () => {},
      refresh: async () => {},
      setUser: () => {},
    };
  }
  return v;
};

const guestEnabled = (process.env.EXPO_PUBLIC_ALLOW_GUEST_LOGIN || "false").toLowerCase() === "true";
const oauthEnabled = (process.env.EXPO_PUBLIC_ALLOW_EMERGENT_OAUTH || "false").toLowerCase() === "true";
/** Hard cap so splash/index never wait forever if SecureStore or network stalls. */
const AUTH_BOOT_MAX_MS = 10000;

function withTimeout<T>(promise: Promise<T>, ms: number, label: string): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const t = setTimeout(() => reject(new Error(`${label} timed out after ${ms}ms`)), ms);
    promise.then(
      (v) => { clearTimeout(t); resolve(v); },
      (e) => { clearTimeout(t); reject(e); },
    );
  });
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [isGuest, setIsGuest] = useState(false);
  const { setAccent, refreshTheme } = useTheme();
  const booted = useRef(false);
  useEffect(() => { setAccent(user?.theme_accent); }, [user?.theme_accent]);
  useEffect(() => { if (user) { refreshTheme().catch(() => {}); } }, [user?.user_id]);

  // Any API call answered with 403 password_change_required → mark the user so the app routes to the change screen.
  useEffect(() => onPasswordChangeRequired(() => {
    setUser((u) => (u && !u.must_change_password ? { ...u, must_change_password: true } : u));
  }), []);

  const refresh = useCallback(async () => {
    try {
      const token = await withTimeout(getToken(), 3000, "getToken");
      if (!token) {
        setUser(null);
        setIsGuest(false);
        return;
      }
      try {
        const res = await api.get("/auth/me", { timeoutMs: 8000 });
        setUser(res.user);
        setIsGuest((await getGuestFlag()) === "1");
      } catch {
        // Unreachable / invalid session → clear and continue to auth screen.
        await clearToken();
        await clearGuestFlag();
        setUser(null);
        setIsGuest(false);
      }
    } catch {
      setUser(null);
      setIsGuest(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    refresh();
    // Absolute failsafe: never leave loading=true past AUTH_BOOT_MAX_MS.
    const failsafe = setTimeout(() => setLoading(false), AUTH_BOOT_MAX_MS);
    return () => clearTimeout(failsafe);
  }, [refresh]);

  const login = async (email: string, password: string) => {
    const res = await api.post("/auth/login", { email, password });
    await setToken(res.token);
    await clearGuestFlag();
    setIsGuest(false);
    const loggedIn = { ...res.user, must_change_password: !!(res.must_change_password ?? res.user?.must_change_password) };
    setUser(loggedIn);
    return loggedIn;
  };

  const register = async (email: string, password: string, name: string, role: string, extra?: { country?: string; timezone?: string; company_name?: string }) => {
    const res = await api.post("/auth/register", { email, password, name, role, ...(extra || {}) });
    await setToken(res.token);
    await clearGuestFlag();
    setIsGuest(false);
    setUser(res.user);
  };

  const loginWithGoogle = async (role?: string) => {
    if (!oauthEnabled) throw new Error("Demo OAuth is disabled. Configure real OAuth or set EXPO_PUBLIC_ALLOW_EMERGENT_OAUTH=true");
    const redirectUrl =
      Platform.OS === "web" ? window.location.origin + "/" : Linking.createURL("auth");
    const authUrl = `https://auth.emergentagent.com/?redirect=${encodeURIComponent(redirectUrl)}`;
    if (Platform.OS === "web") {
      window.location.href = authUrl;
      return;
    }
    const result = await WebBrowser.openAuthSessionAsync(authUrl, redirectUrl);
    if (result.type !== "success" || !result.url) return;
    const url = result.url;
    const hash = url.includes("#") ? url.split("#")[1] : url.split("?")[1] || "";
    const params = new URLSearchParams(hash);
    const sessionId = params.get("session_id");
    if (!sessionId) return;
    const res = await api.post("/auth/google", { session_id: sessionId, role });
    await setToken(res.token);
    await clearGuestFlag();
    setIsGuest(false);
    setUser(res.user);
  };

  const changePassword = async (currentPassword: string, newPassword: string) => {
    const res = await api.post("/auth/change-password", { current_password: currentPassword, new_password: newPassword });
    if (res?.user) setUser({ ...res.user, must_change_password: false });
    else setUser((u) => (u ? { ...u, must_change_password: false } : u));
  };

  const logout = async () => {
    try { await api.post("/auth/logout"); } catch {}
    await clearToken();
    await clearGuestFlag();
    setIsGuest(false);
    setUser(null);
  };

  const loginAsGuest = async () => {
    if (!guestEnabled) throw new Error("Guest/demo login is disabled");
    const res = await api.post("/auth/guest", {});
    await setToken(res.token);
    await setGuestFlag();
    setIsGuest(true);
    setUser(res.user);
  };

  return (
    <Ctx.Provider value={{ user, loading, login, register, loginWithGoogle, loginAsGuest, isGuest, guestEnabled, oauthEnabled, logout, refresh, setUser, changePassword }}>
      {children}
    </Ctx.Provider>
  );
}
