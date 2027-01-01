import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl, Pressable } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import * as Location from "expo-location";
import { api } from "@/src/api";
import { flushQueue, pendingCount } from "@/src/utils/offlineQueue";
import { Screen, Header, Card, Button, StatusPill, colors, spacing } from "@/src/components/UI";

export default function CleanerToday() {
  const router = useRouter();
  const [data, setData] = useState<any>(null);
  const [pending, setPending] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => {
    try { setData(await api.get("/cleaner/today")); setPending(await pendingCount()); } catch {}
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  const clockIn = async (jobId: string) => {
    const { status } = await Location.requestForegroundPermissionsAsync();
    if (status !== "granted") return;
    const loc = await Location.getCurrentPositionAsync({});
    await api.post(`/jobs/${jobId}/clock-in`, { latitude: loc.coords.latitude, longitude: loc.coords.longitude });
    await load();
  };
  return (
    <Screen>
      <Header title="Today" subtitle={data?.date} onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {pending > 0 && <Button title={`Sync ${pending} offline action(s)`} onPress={async () => { await flushQueue(); await load(); }} />}
        {data?.next && (
          <Card style={{ gap: spacing.sm, borderColor: colors.brand, borderWidth: 2 }}>
            <Text style={{ color: colors.muted, fontWeight: "700" }}>UP NEXT</Text>
            <Text style={{ fontSize: 20, fontWeight: "800", color: colors.onSurface }}>{data.next.title}</Text>
            <Text style={{ color: colors.muted }}>{data.next.address}</Text>
            <Text style={{ color: colors.muted }}>{data.next.start_window_from}–{data.next.start_window_to}</Text>
            <StatusPill status={data.next.status} />
            {data.next.status !== "completed" && <Button title="Geofence Clock-In" icon="navigate-outline" onPress={() => clockIn(data.next.job_id)} />}
            <Button title="Open Job" variant="outline" onPress={() => router.push(`/job/${data.next.job_id}`)} />
          </Card>
        )}
        {(data?.agenda || []).map((j: any) => (
          <Pressable key={j.job_id} onPress={() => router.push(`/job/${j.job_id}`)}>
            <Card style={{ gap: 4 }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                <Text style={{ fontWeight: "700", color: colors.onSurface }}>{j.title}</Text>
                <StatusPill status={j.status} small />
              </View>
              <Text style={{ color: colors.muted }}>{j.start_window_from} · {j.address}</Text>
            </Card>
          </Pressable>
        ))}
      </ScrollView>
    </Screen>
  );
}
