import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl, Switch } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "@/src/api";
import { useAuth } from "@/src/AuthContext";
import { localeOf, money, formatDate } from "@/src/locale";
import { Screen, Header, Card, Button, EmptyState, colors, spacing } from "@/src/components/UI";

export default function DriverScreen() {
  const router = useRouter();
  const { user } = useAuth() as any;
  const locale = localeOf(user);
  const [earn, setEarn] = useState<any>(null);
  const [offers, setOffers] = useState<any[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      setErr("");
      const [e, o] = await Promise.all([
        api.get("/driver/earnings"),
        api.get("/driver/offers").catch(() => []),
      ]);
      setEarn(e);
      setOffers(Array.isArray(o) ? o : []);
    } catch (e: any) {
      setErr(e?.message || "Couldn't load driver mode");
    }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const setOnline = async (online: boolean) => {
    try {
      await api.post("/driver/status", { online });
      setEarn((prev: any) => ({ ...(prev || {}), is_online: online }));
    } catch (e: any) {
      setErr(e?.message || "Couldn't update your status");
    }
  };

  const decline = async (jobId: string) => {
    setBusy(jobId);
    try { await api.post(`/driver/decline/${jobId}`, {}); await load(); }
    catch (e: any) { setErr(e?.message || "Couldn't decline that job"); }
    finally { setBusy(""); }
  };

  return (
    <Screen>
      <Header title="Driver Mode" subtitle="Earnings and nearby job offers" onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.gold} />}
      >
        {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
        <Card style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <Ionicons name={earn?.is_online ? "radio-button-on" : "radio-button-off"} size={22} color={earn?.is_online ? colors.sageDeep : colors.muted} />
          <View style={{ flex: 1 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "800" }}>{earn?.is_online ? "You're online" : "You're offline"}</Text>
            <Text style={{ color: colors.muted, fontSize: 12 }}>Go online to receive job offers.</Text>
          </View>
          <Switch value={!!earn?.is_online} onValueChange={setOnline} trackColor={{ true: colors.gold, false: colors.border }} />
        </Card>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: spacing.sm }}>
          {[["Today", earn?.today], ["This week", earn?.week], ["All time", earn?.total]].map(([label, val]: any) => (
            <Card key={label} style={{ flexBasis: "30%", flexGrow: 1, gap: 4 }}>
              <Text style={{ color: colors.muted, fontSize: 12 }}>{label}</Text>
              <Text style={{ color: colors.gold, fontWeight: "800", fontSize: 18 }}>{money(val ?? 0, locale)}</Text>
            </Card>
          ))}
        </View>
        <Text style={{ color: colors.muted }}>{earn?.jobs_today ?? 0} job{(earn?.jobs_today ?? 0) === 1 ? "" : "s"} logged today</Text>

        <Text style={{ fontSize: 13, fontWeight: "800", color: colors.muted, textTransform: "uppercase" }}>Job offers</Text>
        {offers.length === 0 ? (
          <Card><EmptyState icon="briefcase-outline" title="No offers right now" subtitle="New jobs that match your availability will appear here." /></Card>
        ) : offers.map((j) => (
          <Card key={j.job_id} style={{ gap: 6 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>{j.title}</Text>
            <Text style={{ color: colors.muted }}>{j.address}</Text>
            <Text style={{ color: colors.muted }}>{formatDate(j.date, locale)}{j.distance_km != null ? ` · ${j.distance_km} km away` : ""}</Text>
            <Text style={{ color: colors.gold, fontWeight: "700" }}>{money(j.est_earnings ?? 0, locale)} estimated</Text>
            <View style={{ flexDirection: "row", gap: 8 }}>
              <Button title="View job" variant="secondary" onPress={() => router.push(`/job/${j.job_id}`)} style={{ flex: 1 }} />
              <Button title="Decline" variant="outline" loading={busy === j.job_id} onPress={() => decline(j.job_id)} style={{ flex: 1 }} />
            </View>
          </Card>
        ))}
      </ScrollView>
    </Screen>
  );
}
