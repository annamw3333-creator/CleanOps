import { useEffect, useState, useRef } from "react";
import { View, ActivityIndicator, Platform } from "react-native";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { colors } from "@/src/theme";

/** If auth boot stalls, still leave the gate within a few seconds. */
const ROUTE_MAX_MS = 12000;

export default function Index() {
  const { user, loading, loginAsGuest, guestEnabled } = useAuth();
  const router = useRouter();
  const [guestTried, setGuestTried] = useState(false);
  const navigated = useRef(false);
  const wantsGuest = guestEnabled && Platform.OS === "web" && typeof window !== "undefined" &&
    new URLSearchParams(window.location.search).get("guest") === "1";

  const go = (path: "/(tabs)" | "/auth" | "/change-password") => {
    if (navigated.current) return;
    navigated.current = true;
    router.replace(path);
  };

  useEffect(() => {
    if (loading) return;
    if (user) { go(user.must_change_password ? "/change-password" : "/(tabs)"); return; }
    if (wantsGuest && !guestTried) {
      setGuestTried(true);
      loginAsGuest()
        .then(() => go("/(tabs)"))
        .catch(() => go("/auth"));
      return;
    }
    if (!wantsGuest) go("/auth");
  }, [user, loading, wantsGuest, guestTried]);

  useEffect(() => {
    const t = setTimeout(() => {
      if (!navigated.current) go("/auth");
    }, ROUTE_MAX_MS);
    return () => clearTimeout(t);
  }, []);

  return (
    <View style={{ flex: 1, backgroundColor: colors.surfaceInverse, alignItems: "center", justifyContent: "center" }}>
      <ActivityIndicator size="large" color={colors.gold} />
    </View>
  );
}
