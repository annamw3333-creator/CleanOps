import React, { useEffect, useState } from "react";
import { Text, ScrollView, Platform } from "react-native";
import { useRouter, useLocalSearchParams } from "expo-router";
import * as Linking from "expo-linking";
import * as WebBrowser from "expo-web-browser";
import { useAuth } from "@/src/AuthContext";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, colors, spacing } from "@/src/components/UI";
import { PlanCards, PrivacyNote, TRIAL_HEADLINE, Plan } from "@/src/components/Plans";

export default function SubscriptionScreen() {
  const router = useRouter();
  const { user, refresh } = useAuth() as any;
  const params = useLocalSearchParams<{ session_id?: string; canceled?: string }>();
  const [founding, setFounding] = useState<any>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const trial = (user as any)?.trial;

  useEffect(() => {
    api.get("/billing/founding-status").then(setFounding).catch(() => {});
  }, []);

  useEffect(() => {
    if (!params.session_id) return;
    api.get("/billing/status/" + params.session_id)
      .then(async (r: any) => {
        setMsg(r.paid ? "Thank you — your plan is active." : "Payment not completed yet.");
        if (refresh) await refresh();
      })
      .catch((e: any) => setMsg(e.message));
  }, [params.session_id]);

  const choose = async (tier: Plan["key"]) => {
    setBusy(tier); setMsg("");
    try {
      const redirect = Platform.OS === "web" && typeof window !== "undefined"
        ? window.location.origin + "/subscription"
        : Linking.createURL("subscription");
      const r = await api.post("/billing/checkout", { tier, redirect_url: redirect });
      if (!r.checkout_url) throw new Error("Checkout is unavailable right now.");
      if (Platform.OS === "web" && typeof window !== "undefined") window.location.href = r.checkout_url;
      else await WebBrowser.openBrowserAsync(r.checkout_url);
    } catch (e: any) {
      setMsg(e.message || "Checkout is unavailable right now.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Screen>
      <Header title="Plans" subtitle="Choose the plan that fits your company" onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}>
        {trial?.active ? (
          <Card><Text style={{ color: colors.onSurface, fontWeight: "700" }}>{trial.days_left} {trial.days_left === 1 ? "day" : "days"} left in your free trial</Text>
            <Text style={{ color: colors.muted, marginTop: 4 }}>Pick a plan whenever you're ready — nothing changes until you do.</Text></Card>
        ) : !trial ? (
          <Card><Text style={{ color: colors.gold, fontWeight: "800" }}>{TRIAL_HEADLINE}</Text></Card>
        ) : null}
        {msg ? <Text style={{ color: colors.onSurface }}>{msg}</Text> : null}
        {params.canceled ? <Text style={{ color: colors.muted }}>Checkout canceled — no charge was made.</Text> : null}
        {founding ? (
          <Text style={{ color: colors.muted }}>
            {founding.spots_left > 0
              ? founding.spots_left + " of " + founding.limit + " Founding Partner spots left."
              : "All Founding Partner spots have been claimed."}
          </Text>
        ) : null}
        <PlanCards onChoose={choose} busy={busy} />
        {user ? (
          <Button title="Manage billing" variant="outline" onPress={async () => {
            try {
              const r = await api.post("/billing/portal", {});
              if (r.url) {
                if (Platform.OS === "web" && typeof window !== "undefined") window.location.href = r.url;
                else await WebBrowser.openBrowserAsync(r.url);
              }
            } catch (e: any) { setMsg(e.message); }
          }} />
        ) : null}
        <PrivacyNote />
      </ScrollView>
    </Screen>
  );
}
