import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl, StyleSheet } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "@/src/api";
import { Screen, Header, Card, colors, spacing } from "@/src/components/UI";

export default function ScheduleBoard() {
  const router = useRouter();
  const [data, setData] = useState<any>(null);
  const [refreshing, setRefreshing] = useState(false);
  const date = new Date().toISOString().slice(0, 10);
  const load = useCallback(async () => {
    try { setData(await api.get(`/schedule/day?date=${date}`)); } catch {}
  }, [date]);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  return (
    <Screen>
      <Header title="Schedule Board" subtitle={date} onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {(data?.warnings || []).map((w: any, i: number) => (
          <Card key={i} style={{ borderLeftWidth: 4, borderLeftColor: w.type === "overlap" ? colors.error : colors.gold }}>
            <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{w.type === "overlap" ? "Overlap" : "Drive time"}</Text>
            <Text style={{ color: colors.muted, marginTop: 4 }}>{w.message}</Text>
          </Card>
        ))}
        {(data?.columns || []).map((col: any) => (
          <Card key={col.cleaner_id} style={{ gap: spacing.sm }}>
            <Text style={{ fontWeight: "800", color: colors.onSurface }}>{col.cleaner_name || (col.cleaner_id === "_unassigned" ? "Unassigned" : "Cleaner")}</Text>
            {(col.jobs || []).map((j: any) => (
              <View key={j.job_id} style={styles.row}>
                <Ionicons name="time-outline" size={16} color={colors.brand} />
                <Text style={{ flex: 1, color: colors.onSurface }}>{j.start_window_from}–{j.start_window_to} · {j.title}</Text>
              </View>
            ))}
          </Card>
        ))}
        {!data?.columns?.length && <Text style={{ color: colors.muted }}>No jobs scheduled today.</Text>}
      </ScrollView>
    </Screen>
  );
}
const styles = StyleSheet.create({ row: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 6 } });
