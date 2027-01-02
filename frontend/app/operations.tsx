import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api, getBackendBaseUrl, getToken } from "@/src/api";
import { useAuth } from "@/src/AuthContext";
import { localeOf, money } from "@/src/locale";
import { Screen, Header, Card, Button, colors, spacing } from "@/src/components/UI";

function Stat({ icon, label, value }: { icon: any; label: string; value: string }) {
  return (
    <Card style={{ flexBasis: "47%", flexGrow: 1, gap: 6 }}>
      <Ionicons name={icon} size={20} color={colors.gold} />
      <Text style={{ color: colors.muted, fontSize: 12 }}>{label}</Text>
      <Text style={{ color: colors.onSurface, fontSize: 22, fontWeight: "800" }}>{value}</Text>
    </Card>
  );
}

export default function OperationsScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const locale = localeOf(user);
  const [m, setM] = useState<any>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [pdfMsg, setPdfMsg] = useState("");

  const load = useCallback(async () => {
    try { setError(""); setM(await api.get("/metrics")); }
    catch (e: any) { setError(e?.message || "Couldn't load metrics"); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const dayPdf = async () => {
    const d = new Date().toISOString().slice(0, 10);
    const url = `${getBackendBaseUrl()}/api/reports/day.pdf?date=${d}`;
    try {
      const token = await getToken();
      const res = await fetch(url, { headers: { Authorization: "Bearer " + token } });
      if (!res.ok) throw new Error("Couldn't create the day report");
      const blob = await res.blob();
      if (typeof window !== "undefined" && (window as any).document) {
        const href = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = href; a.download = `cleanops-day-${d}.pdf`;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(href), 5000);
        setPdfMsg("Day report downloaded.");
      }
    } catch (e: any) {
      setPdfMsg(e?.message || "Couldn't create the day report");
    }
  };

  return (
    <Screen>
      <Header title="Command Center" subtitle="Today at a glance" onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.gold} />}
      >
        {error ? <Text style={{ color: colors.error }}>{error}</Text> : null}
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: spacing.sm }}>
          <Stat icon="cash-outline" label="Revenue today" value={money(m?.revenue_today ?? 0, locale)} />
          <Stat icon="wallet-outline" label="Payroll owed" value={money(m?.payroll_owed ?? 0, locale)} />
          <Stat icon="people-outline" label="Cleaners on active jobs" value={String(m?.active_cleaners ?? 0)} />
          <Stat icon="checkmark-done-outline" label="Completed today" value={String(m?.completed_today ?? 0)} />
          <Stat icon="trophy-outline" label="Completed (all time)" value={String(m?.completed_total ?? 0)} />
        </View>
        <Button title="Download today's day report (PDF)" icon="download-outline" variant="outline" onPress={dayPdf} />
        {pdfMsg ? <Text style={{ color: colors.muted }}>{pdfMsg}</Text> : null}
        <Button title="Open schedule board" icon="calendar-outline" variant="secondary" onPress={() => router.push("/schedule-board")} />
      </ScrollView>
    </Screen>
  );
}
