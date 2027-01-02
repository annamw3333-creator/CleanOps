import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { api } from "@/src/api";
import { useAuth } from "@/src/AuthContext";
import { localeOf, money, formatDate } from "@/src/locale";
import { Screen, Header, Card, Button, EmptyState, Avatar, colors, spacing } from "@/src/components/UI";

export default function ReconcileScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const locale = localeOf(user);
  const [data, setData] = useState<any>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try { setError(""); setData(await api.get("/reconcile")); }
    catch (e: any) { setError(e?.message || "Couldn't load payroll"); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const markPaid = async (jobId: string, paid: boolean) => {
    setBusy(jobId);
    try { await api.post(`/jobs/${jobId}/mark-paid`, { paid }); await load(); }
    catch (e: any) { setError(e?.message || "Couldn't update payment"); }
    finally { setBusy(""); }
  };

  const t = data?.totals || {};
  const cleaners: any[] = data?.payroll_by_cleaner || [];

  return (
    <Screen>
      <Header title="Payroll Reconciliation" subtitle="Completed jobs and cleaner pay" onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.gold} />}
      >
        {error ? <Text style={{ color: colors.error }}>{error}</Text> : null}
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: spacing.sm }}>
          {[
            ["Payroll owed", t.payroll_owed, colors.gold],
            ["Payroll paid", t.payroll_paid, colors.sage],
            ["Revenue (completed)", t.revenue_total, colors.onSurface],
            ["Revenue today", t.revenue_today, colors.onSurface],
          ].map(([label, val, col]: any) => (
            <Card key={label} style={{ flexBasis: "47%", flexGrow: 1, gap: 4 }}>
              <Text style={{ color: colors.muted, fontSize: 12 }}>{label}</Text>
              <Text style={{ color: col, fontSize: 20, fontWeight: "800" }}>{money(val ?? 0, locale)}</Text>
            </Card>
          ))}
        </View>

        {data && cleaners.length === 0 ? (
          <Card><EmptyState icon="cash-outline" title="Nothing to reconcile yet" subtitle="Completed jobs with assigned cleaners will show up here." /></Card>
        ) : null}

        {cleaners.map((c) => (
          <Card key={c.cleaner_id} style={{ gap: 8 }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
              <Avatar uri={c.avatar || undefined} name={c.name} size={40} />
              <View style={{ flex: 1 }}>
                <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 16 }}>{c.name || "Cleaner"}</Text>
                <Text style={{ color: colors.muted, fontSize: 12 }}>{(c.jobs || []).length} completed job{(c.jobs || []).length === 1 ? "" : "s"}</Text>
              </View>
              <View style={{ alignItems: "flex-end" }}>
                <Text style={{ color: colors.gold, fontWeight: "800" }}>{money(c.total_owed ?? 0, locale)}</Text>
                <Text style={{ color: colors.muted, fontSize: 11 }}>owed</Text>
              </View>
            </View>
            {(c.jobs || []).map((j: any) => (
              <View key={j.job_id} style={{ flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 8, borderTopWidth: 1, borderTopColor: colors.divider }}>
                <View style={{ flex: 1 }}>
                  <Text style={{ color: colors.onSurface }} numberOfLines={1}>{j.title}</Text>
                  <Text style={{ color: colors.muted, fontSize: 12 }}>{formatDate(j.date, locale)} · {j.hours || 0} h · {money(j.pay ?? 0, locale)}</Text>
                </View>
                <Button
                  title={j.paid ? "Paid" : "Mark paid"}
                  variant={j.paid ? "outline" : "secondary"}
                  loading={busy === j.job_id}
                  onPress={() => markPaid(j.job_id, !j.paid)}
                  style={{ paddingVertical: 7, paddingHorizontal: 12 }}
                />
              </View>
            ))}
          </Card>
        ))}
      </ScrollView>
    </Screen>
  );
}
