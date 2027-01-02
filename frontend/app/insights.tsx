import { useAuth } from "@/src/AuthContext";
import { localeOf, money } from "@/src/locale";
import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { api } from "@/src/api";
import { Screen, Header, Card, colors, spacing } from "@/src/components/UI";

export default function Insights() {
  const router = useRouter();
  const { user } = useAuth();
  const locale = localeOf(user);
  const [data, setData] = useState<any>(null);
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => { try { setData(await api.get("/insights/summary")); } catch {} }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  return (
    <Screen>
      <Header title="Insights" subtitle="Jobs/hour · margin · weak clients" onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        <View style={{ flexDirection: "row", gap: spacing.sm }}>
          <Card style={{ flex: 1 }}><Text style={{ color: colors.muted }}>Jobs/hour</Text><Text style={{ fontSize: 22, fontWeight: "800", color: colors.onSurface }}>{data?.jobs_per_hour ?? "—"}</Text></Card>
          <Card style={{ flex: 1 }}><Text style={{ color: colors.muted }}>Margin %</Text><Text style={{ fontSize: 22, fontWeight: "800", color: colors.onSurface }}>{data?.margin_pct ?? "—"}%</Text></Card>
        </View>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface }}>Revenue proxy ${data?.revenue_proxy ?? 0}</Text>
          <Text style={{ color: colors.muted }}>payroll {money(data?.payroll_cost ?? 0, locale)} · margin {money(data?.margin_proxy ?? 0, locale)}</Text>
        </Card>
        <Text style={{ fontWeight: "800", color: colors.onSurface }}>Weak clients</Text>
        {(data?.weak_clients || []).map((c: any) => (
          <Card key={c.client_name}>
            <Text style={{ fontWeight: "700", color: colors.onSurface }}>{c.client_name}</Text>
            <Text style={{ color: colors.muted }}>score {c.weak_score} · jobs {c.jobs} · redos {c.redos}</Text>
          </Card>
        ))}
      </ScrollView>
    </Screen>
  );
}
