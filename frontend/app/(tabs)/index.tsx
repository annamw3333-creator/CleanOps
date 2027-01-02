import React, { useCallback, useState } from "react";
import {
  Text, ScrollView, RefreshControl, View, TextInput, Pressable, Modal,
} from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { localeOf, formatDate, formatTime, money } from "@/src/locale";
import { api } from "@/src/api";
import {
  Screen, Header, Card, Button, StatusPill, EmptyState, AdBanner, colors, spacing,
} from "@/src/components/UI";

export function JobRow({ job, onPress }: { job: any; onPress: () => void }) {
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
    </Card>
  );
}

function ShoutOutsSection({ user }: { user: any }) {
  const [items, setItems] = useState<any[]>([]);
  const [staff, setStaff] = useState<any[]>([]);
  const [open, setOpen] = useState(false);
  const [body, setBody] = useState("");
  const [tagged, setTagged] = useState<string[]>([]);
  const [msg, setMsg] = useState("");
  const isMgmt = [
    "business_owner", "company_owner", "owner_cleaner", "manager", "district_manager", "admin",
  ].includes(user?.role);

  const load = useCallback(async () => {
    try {
      const r = await api.get("/shoutouts?limit=20");
      setItems(r.shoutouts || []);
    } catch (e: any) {
      setMsg(e.message || "");
    }
  }, []);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  const openCompose = async () => {
    setOpen(true);
    try {
      const d = await api.get("/shoutouts/staff-directory");
      setStaff(d.staff || []);
    } catch { /* ignore */ }
  };

  const toggleTag = (id: string) => {
    setTagged((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const submit = async () => {
    if (!body.trim()) return;
    try {
      await api.post("/shoutouts", { body: body.trim(), tagged_user_ids: tagged, visibility: "company" });
      setBody("");
      setTagged([]);
      setOpen(false);
      setMsg("Shout out posted");
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const remove = async (id: string) => {
    try {
      await api.delete(`/shoutouts/${id}`);
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  return (
    <View style={{ gap: spacing.md }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <Text style={{ fontSize: 18, fontWeight: "700", color: colors.onSurface }}>Shout Outs</Text>
        <Button title="Recognize" icon="megaphone-outline" onPress={openCompose} />
      </View>
      <Text style={{ color: colors.muted, fontSize: 13 }}>
        Celebrate picking up shifts, staying late, helping a teammate or client.
      </Text>
      {msg ? <Text style={{ color: colors.muted, fontSize: 12 }}>{msg}</Text> : null}
      {items.length === 0 ? (
        <Card>
          <EmptyState icon="heart-outline" title="No shout outs yet" subtitle="Be the first to recognize someone" />
        </Card>
      ) : (
        items.map((s) => (
          <Card key={s.shoutout_id} style={{ gap: 6 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
              <Text style={{ fontWeight: "700", color: colors.onSurface }}>{s.author_name}</Text>
              <Text style={{ color: colors.muted, fontSize: 11 }}>
                {s.created_at ? String(s.created_at).slice(0, 16).replace("T", " ") : ""}
              </Text>
            </View>
            <Text style={{ color: colors.onSurface }}>{s.body}</Text>
            {(s.tagged || []).length > 0 ? (
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
                {(s.tagged || []).map((t: any) => (
                  <View
                    key={t.user_id}
                    style={{ backgroundColor: (colors.brand || "#1A5F7A") + "22", paddingHorizontal: 8, paddingVertical: 3, borderRadius: 12 }}
                  >
                    <Text style={{ color: colors.brand, fontSize: 12 }}>@{t.name}</Text>
                  </View>
                ))}
              </View>
            ) : null}
            {(isMgmt || s.author_id === user?.user_id) ? (
              <Pressable onPress={() => remove(s.shoutout_id)}>
                <Text style={{ color: "#c44", fontSize: 12, marginTop: 4 }}>Delete</Text>
              </Pressable>
            ) : null}
          </Card>
        ))
      )}

      <Modal visible={open} animationType="slide" transparent>
        <View style={{ flex: 1, backgroundColor: "#000a", justifyContent: "flex-end" }}>
          <View
            style={{
              backgroundColor: colors.surface,
              borderTopLeftRadius: 16,
              borderTopRightRadius: 16,
              padding: spacing.lg,
              maxHeight: "85%",
              gap: spacing.md,
            }}
          >
            <Text style={{ fontSize: 18, fontWeight: "700", color: colors.onSurface }}>New Shout Out</Text>
            <TextInput
              value={body}
              onChangeText={setBody}
              placeholder="Who went above and beyond?"
              placeholderTextColor={colors.muted}
              multiline
              style={{
                minHeight: 90,
                borderWidth: 1,
                borderColor: colors.border || "#333",
                borderRadius: 10,
                padding: 12,
                color: colors.onSurface,
                textAlignVertical: "top",
              }}
            />
            <Text style={{ color: colors.muted, fontWeight: "600" }}>Tag teammates</Text>
            <ScrollView style={{ maxHeight: 180 }}>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                {staff.map((s) => {
                  const on = tagged.includes(s.user_id);
                  return (
                    <Pressable
                      key={s.user_id}
                      onPress={() => toggleTag(s.user_id)}
                      style={{
                        paddingHorizontal: 10,
                        paddingVertical: 6,
                        borderRadius: 16,
                        backgroundColor: on ? colors.brand : (colors.surfaceSecondary || "#222"),
                      }}
                    >
                      <Text style={{ color: on ? "#fff" : colors.onSurface, fontSize: 13 }}>{s.name}</Text>
                    </Pressable>
                  );
                })}
              </View>
            </ScrollView>
            <View style={{ flexDirection: "row", gap: 10 }}>
              <Button title="Cancel" variant="outline" onPress={() => setOpen(false)} style={{ flex: 1 }} />
              <Button title="Post" onPress={submit} style={{ flex: 1 }} disabled={!body.trim()} />
            </View>
          </View>
        </View>
      </Modal>
    </View>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const router = useRouter();
  const [stats, setStats] = useState<any>(null);
  const [jobs, setJobs] = useState<any[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const isCleaner = user?.role === "cleaner";
  const isOwner =
    user?.role === "company_owner" ||
    user?.role === "owner_cleaner" ||
    user?.role === "admin" ||
    user?.role === "business_owner";

  const load = useCallback(async () => {
    try {
      setStats(await api.get("/stats"));
      setJobs(await api.get(`/jobs?scope=${isCleaner ? "assigned" : "mine"}`));
    } catch { /* ignore */ }
  }, [isCleaner]);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  const upcoming = jobs.filter((j) => j.status !== "completed").slice(0, 5);

  return (
    <Screen>
      <Header
        title={`Hi, ${user?.name?.split(" ")[0] || "there"}`}
        subtitle={isCleaner ? "Your work" : "Command center"}
      />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.lg, paddingBottom: 100 }}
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
        {user?.ads_enabled ? <AdBanner onUpgrade={() => router.push("/subscription")} /> : null}

        <ShoutOutsSection user={user} />

        {isCleaner ? <Button title="Today's Flow" icon="sunny-outline" onPress={() => router.push("/today")} /> : null}
        {isOwner ? (
          <>
            <Button title="Ops Hub" icon="grid-outline" onPress={() => router.push("/ops-hub")} />
            <Button title="Schedule Board" variant="outline" onPress={() => router.push("/schedule-board")} />
            <Button title="Insights" variant="outline" onPress={() => router.push("/insights")} />
          </>
        ) : null}
        {!isCleaner ? <Button title="Create Job" icon="add-circle-outline" onPress={() => router.push("/post-job")} /> : null}

        <Text style={{ fontSize: 18, fontWeight: "700", color: colors.onSurface }}>Active Jobs</Text>
        {upcoming.length === 0 ? (
          <Card><EmptyState icon="calendar-outline" title="No active jobs" /></Card>
        ) : (
          upcoming.map((j) => <JobRow key={j.job_id} job={j} onPress={() => router.push(`/job/${j.job_id}`)} />)
        )}
        <Text style={{ color: colors.muted }}>
          Pending {stats?.pending ?? 0} · Active {stats?.in_progress ?? 0} · Done {stats?.completed ?? 0}
        </Text>
      </ScrollView>
    </Screen>
  );
}
