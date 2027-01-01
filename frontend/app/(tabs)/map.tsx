import React, { useCallback, useState } from "react";
import { Text, ScrollView, RefreshControl, View } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { api } from "@/src/api";
import {
  Screen, Header, Card, Button, StatusPill, EmptyState, colors, spacing,
} from "@/src/components/UI";

function AvailableJobCard({ job, onPress }: { job: any; onPress: () => void }) {
  return (
    <Card onPress={onPress} style={{ gap: spacing.sm, borderLeftWidth: 4, borderLeftColor: colors.brand }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
        <Text style={{ fontSize: 16, fontWeight: "700", color: colors.onSurface, flex: 1 }}>{job.title}</Text>
        <StatusPill status={job.status} small />
      </View>
      <Text style={{ color: colors.muted }}>{job.address}</Text>
      <Text style={{ color: colors.muted }}>
        {job.date} · {job.start_window_from || "—"}–{job.start_window_to || "—"}
      </Text>
      {job.pay_rate != null && job.pay_rate !== "" ? (
        <Text style={{ color: colors.brand, fontWeight: "600" }}>${job.pay_rate}/hr</Text>
      ) : null}
    </Card>
  );
}

export default function MapTab() {
  const router = useRouter();
  const [jobs, setJobs] = useState<any[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const data = await api.get("/jobs?scope=available");
      setJobs(Array.isArray(data) ? data : data?.jobs || []);
    } catch (e: any) {
      setError(e.message || "Failed to load available jobs");
      setJobs([]);
    }
  }, []);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  return (
    <Screen>
      <Header title="Map" subtitle="Available jobs near you" />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 100 }}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={async () => {
              setRefreshing(true);
              await load();
              setRefreshing(false);
            }}
          />
        }
      >
        <Button title="Open Live Map" icon="map-outline" onPress={() => router.push("/live-map")} />

        {error ? <Text style={{ color: colors.error }}>{error}</Text> : null}

        <Text style={{ fontSize: 18, fontWeight: "700", color: colors.onSurface }}>Available Jobs</Text>

        {jobs.length === 0 ? (
          <Card>
            <EmptyState
              icon="map-outline"
              title="No available jobs"
              subtitle="Check back later or open the live map"
              actionLabel="Open Live Map"
              onAction={() => router.push("/live-map")}
            />
          </Card>
        ) : (
          jobs.map((j) => (
            <AvailableJobCard
              key={j.job_id}
              job={j}
              onPress={() => router.push(`/job/${j.job_id}`)}
            />
          ))
        )}
      </ScrollView>
    </Screen>
  );
}
