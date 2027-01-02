import { localeOf, formatDate, formatTime, money } from "@/src/locale";
import React, { useCallback, useMemo, useState } from "react";
import { Text, ScrollView, RefreshControl, View, Pressable } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { api } from "@/src/api";
import {
  Screen, Header, Card, Button, StatusPill, EmptyState, colors, spacing,
} from "@/src/components/UI";

type FilterKey = "all" | "active" | "pending" | "done";

const FILTERS: { key: FilterKey; label: string }[] = [
  { key: "all", label: "All" },
  { key: "active", label: "Active" },
  { key: "pending", label: "Pending" },
  { key: "done", label: "Done" },
];

function matchesFilter(job: any, filter: FilterKey) {
  const status = String(job?.status || "").toLowerCase();
  if (filter === "all") return true;
  if (filter === "pending") return status === "pending";
  if (filter === "done") return status === "completed" || status === "cancelled";
  // Active = not completed/cancelled
  return status !== "completed" && status !== "cancelled";
}

/** Local JobRow extension (avoids circular import with index; includes pay_rate). */
function JobCard({ job, onPress }: { job: any; onPress: () => void }) {
  const { user } = useAuth();
  const locale = localeOf(user);
  return (
    <Card onPress={onPress} style={{ gap: spacing.sm, borderLeftWidth: 4, borderLeftColor: colors.brand }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
        <Text style={{ fontSize: 16, fontWeight: "700", color: colors.onSurface, flex: 1 }}>{job.title}</Text>
        <StatusPill status={job.status} small />
      </View>
      <Text style={{ color: colors.muted }}>{job.address}</Text>
      <Text style={{ color: colors.muted }}>
        {formatDate(job.date, locale)} · {formatTime(job.start_window_from, locale) || "—"}–{formatTime(job.start_window_to, locale) || "—"}
      </Text>
      {job.pay_rate != null && job.pay_rate !== "" ? (
        <Text style={{ color: colors.brand, fontWeight: "600" }}>{money(job.pay_rate, locale)}/hr</Text>
      ) : null}
    </Card>
  );
}

export default function WorkHub() {
  const { user } = useAuth();
  const router = useRouter();
  const isCleaner = user?.role === "cleaner";
  const [jobs, setJobs] = useState<any[]>([]);
  const [filter, setFilter] = useState<FilterKey>("all");
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const scope = isCleaner ? "assigned" : "mine";
      const data = await api.get(`/jobs?scope=${scope}`);
      setJobs(Array.isArray(data) ? data : data?.jobs || []);
    } catch (e: any) {
      setError(e.message || "Failed to load jobs");
      setJobs([]);
    }
  }, [isCleaner]);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  const filtered = useMemo(() => jobs.filter((j) => matchesFilter(j, filter)), [jobs, filter]);

  return (
    <Screen>
      <Header
        title={isCleaner ? "Jobs" : "Work Hub"}
        subtitle={isCleaner ? "Your assigned work" : "Jobs you own"}
      />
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
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
          {FILTERS.map((f) => {
            const on = filter === f.key;
            return (
              <Pressable
                key={f.key}
                onPress={() => setFilter(f.key)}
                style={{
                  paddingHorizontal: 14,
                  paddingVertical: 8,
                  borderRadius: 20,
                  backgroundColor: on ? colors.brand : (colors.surfaceSecondary || "#222"),
                  borderWidth: on ? 0 : 1,
                  borderColor: colors.border || "#333",
                }}
              >
                <Text style={{ color: on ? "#fff" : colors.onSurface, fontWeight: "600", fontSize: 13 }}>
                  {f.label}
                </Text>
              </Pressable>
            );
          })}
        </View>

        {error ? <Text style={{ color: colors.error }}>{error}</Text> : null}

        {!isCleaner ? (
          <Button title="Create Job" icon="add-circle-outline" onPress={() => router.push("/post-job")} />
        ) : null}

        {filtered.length === 0 ? (
          <Card>
            <EmptyState
              icon="briefcase-outline"
              title={filter === "all" ? "No jobs yet" : `No ${FILTERS.find((f) => f.key === filter)?.label.toLowerCase()} jobs`}
              subtitle={isCleaner ? "Assigned jobs will show up here" : "Create a job to get started"}
              actionLabel={!isCleaner ? "Create Job" : undefined}
              onAction={!isCleaner ? () => router.push("/post-job") : undefined}
            />
          </Card>
        ) : (
          filtered.map((j) => (
            <JobCard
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
