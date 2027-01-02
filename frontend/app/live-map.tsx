import React, { useCallback, useMemo, useState } from "react";
import { View, Text, ScrollView, RefreshControl, Pressable, useWindowDimensions, Platform } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "@/src/api";
import { useAuth } from "@/src/AuthContext";
import { localeOf, formatDate, formatTime } from "@/src/locale";
import LiveFleetMap, { MapMarker } from "@/src/components/LiveFleetMap";
import { Screen, Header, Card, Button, StatusPill, EmptyState, Avatar, colors, spacing } from "@/src/components/UI";

const STATUS_COLOR: Record<string, string> = {
  pending: "#D4AF37",
  in_progress: "#3A9BD5",
  completed: "#2B7043",
};

const PHASE_LABEL: Record<string, string> = {
  enroute: "On the way",
  on_my_way: "On the way",
  on_site: "On site",
  arrived: "On site",
  started: "On site",
};

function initials(name?: string) {
  return (name || "?").split(/\s+/).map((w) => w[0]).filter(Boolean).slice(0, 2).join("").toUpperCase();
}

function ago(iso?: string) {
  if (!iso) return "";
  const t = new Date(iso.endsWith("Z") || /[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z").getTime();
  if (!Number.isFinite(t)) return "";
  const mins = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (mins < 1) return "just now";
  if (mins === 1) return "1 min ago";
  if (mins < 60) return mins + " min ago";
  return Math.round(mins / 60) + " h ago";
}

function crewNames(job: any) {
  const names = (job.assigned_cleaners_info || []).map((c: any) => c.name).filter(Boolean);
  return names.length ? names.join(", ") : "Unassigned";
}

export default function LiveMapScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const locale = localeOf(user);
  const { height, width } = useWindowDimensions();
  const [jobs, setJobs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  const load = useCallback(async () => {
    try {
      setError("");
      const data = await api.get("/fleet/live");
      setJobs(Array.isArray(data) ? data : data?.jobs || []);
      setUpdatedAt(new Date());
    } catch (e: any) {
      setError(e?.message || "Couldn't load the live map");
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(useCallback(() => {
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load]));

  const markers = useMemo<MapMarker[]>(() => {
    const out: MapMarker[] = [];
    for (const j of jobs) {
      const lat = Number(j.latitude), lng = Number(j.longitude);
      if (Number.isFinite(lat) && Number.isFinite(lng) && !(lat === 0 && lng === 0)) {
        out.push({
          id: "job-" + j.job_id,
          latitude: lat,
          longitude: lng,
          kind: "job",
          color: STATUS_COLOR[j.status] || colors.gold,
          label: j.title || "Job",
          sublabel: [j.address, crewNames(j)].filter(Boolean).join(" · "),
          onPress: () => router.push(`/job/${j.job_id}`),
        });
      }
      for (const c of j.live_cleaners || []) {
        const clat = Number(c.latitude), clng = Number(c.longitude);
        if (!Number.isFinite(clat) || !Number.isFinite(clng)) continue;
        out.push({
          id: "crew-" + j.job_id + "-" + c.user_id,
          latitude: clat,
          longitude: clng,
          kind: "crew",
          color: "#7ED6A5",
          badge: initials(c.name),
          label: c.name || "Cleaner",
          sublabel: (PHASE_LABEL[c.phase] || "On the way") + " · " + (j.title || "Job"),
        });
      }
    }
    return out;
  }, [jobs, router]);

  const crew = useMemo(() => {
    const out: any[] = [];
    for (const j of jobs) for (const c of j.live_cleaners || []) out.push({ ...c, job: j });
    return out;
  }, [jobs]);

  const mapHeight = Math.max(280, Math.min(Platform.OS === "web" && width >= 768 ? 460 : 380, Math.round(height * 0.48)));
  const openJob = (id: string) => router.push(`/job/${id}`);

  return (
    <Screen>
      <Header
        title="Live Crew Map"
        subtitle={updatedAt ? "Updated " + updatedAt.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "Jobs and crew in real time"}
        onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))}
        right={
          <Pressable onPress={load} hitSlop={10} testID="live-map-refresh" style={{ padding: 6 }}>
            <Ionicons name="refresh" size={22} color={colors.gold} />
          </Pressable>
        }
      />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.gold} />}
      >
        {error ? (
          <Card style={{ borderLeftWidth: 4, borderLeftColor: colors.error }}>
            <Text style={{ color: colors.error }}>{error}</Text>
          </Card>
        ) : null}

        <LiveFleetMap markers={markers} height={mapHeight} />

        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 14, paddingHorizontal: 4 }}>
          {[["#D4AF37", "Scheduled job"], ["#3A9BD5", "Job in progress"], ["#7ED6A5", "Cleaner live location"]].map(([c, l]) => (
            <View key={l} style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
              <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: c, borderWidth: 2, borderColor: "#fff" }} />
              <Text style={{ color: colors.muted, fontSize: 12 }}>{l}</Text>
            </View>
          ))}
        </View>

        {loading ? null : jobs.length === 0 ? (
          <Card>
            <EmptyState
              icon="map-outline"
              title="No active jobs right now"
              subtitle="Scheduled and in-progress jobs appear here, along with cleaners who are on the way or on site."
              actionLabel="Create a job"
              onAction={() => router.push("/post-job")}
            />
          </Card>
        ) : (
          <>
            <Text style={{ fontSize: 13, fontWeight: "800", color: colors.muted, textTransform: "uppercase", marginTop: 4 }}>
              Crew on the move ({crew.length})
            </Text>
            {crew.length === 0 ? (
              <Card>
                <Text style={{ color: colors.muted }}>No cleaners are sharing a live location right now. Locations appear when a cleaner taps "On My Way" or checks in, and stay visible for 60 minutes.</Text>
              </Card>
            ) : (
              crew.map((c) => (
                <Card key={c.user_id + c.job.job_id} onPress={() => openJob(c.job.job_id)} style={{ flexDirection: "row", alignItems: "center", gap: spacing.md }}>
                  <Avatar name={c.name} size={40} />
                  <View style={{ flex: 1 }}>
                    <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{c.name || "Cleaner"}</Text>
                    <Text style={{ color: colors.muted, fontSize: 13 }}>{PHASE_LABEL[c.phase] || "On the way"} · {c.job.title}</Text>
                  </View>
                  <Text style={{ color: colors.muted, fontSize: 12 }}>{ago(c.updated_at)}</Text>
                </Card>
              ))
            )}

            <Text style={{ fontSize: 13, fontWeight: "800", color: colors.muted, textTransform: "uppercase", marginTop: 4 }}>
              Active jobs ({jobs.length})
            </Text>
            {jobs.map((j) => (
              <Card key={j.job_id} onPress={() => openJob(j.job_id)} style={{ gap: 6, borderLeftWidth: 4, borderLeftColor: STATUS_COLOR[j.status] || colors.brand }}>
                <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 8 }}>
                  <Text style={{ fontSize: 16, fontWeight: "700", color: colors.onSurface, flex: 1 }}>{j.title}</Text>
                  <StatusPill status={j.status} small />
                </View>
                <Text style={{ color: colors.muted }}>{j.address}</Text>
                <Text style={{ color: colors.muted }}>
                  {formatDate(j.date, locale)} · {formatTime(j.start_window_from, locale) || "—"}–{formatTime(j.start_window_to, locale) || "—"}
                </Text>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                  <Ionicons name="people-outline" size={15} color={colors.gold} />
                  <Text style={{ color: colors.onSurface, fontSize: 13 }}>{crewNames(j)}</Text>
                </View>
              </Card>
            ))}
          </>
        )}
        {!loading && jobs.length === 0 ? (
          <Button title="Refresh" variant="outline" icon="refresh" onPress={load} />
        ) : null}
      </ScrollView>
    </Screen>
  );
}
