import React, { useCallback, useEffect, useMemo, useState } from "react";
import { View, Text, ScrollView, Pressable, Image, Modal, ActivityIndicator, Platform } from "react-native";
import { useRouter, useLocalSearchParams, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import * as ImagePicker from "expo-image-picker";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, StatusPill, Avatar, colors, spacing } from "@/src/components/UI";
import { useTheme } from "@/src/ThemeContext";
import { useAuth } from "@/src/AuthContext";
import { localeOf, formatDate, formatTime, money } from "@/src/locale";

const MANAGER_ROLES = ["company_owner", "owner_cleaner", "business_owner", "manager", "district_manager", "admin"];

const CLEAN_TYPE_LABEL: Record<string, string> = {
  standard: "Standard clean",
  deep: "Deep clean",
  airbnb: "Guest turnover",
  move_out: "Move-out clean",
};

const LIVE_LABEL: Record<string, string> = {
  on_my_way: "On the way",
  started: "Started",
  completed: "Completed",
};

function imgSrc(v?: string | null) {
  if (!v) return undefined;
  return v.startsWith("data:") || v.startsWith("http") || v.startsWith("blob:") ? v : "data:image/jpeg;base64," + v;
}

/** Resize/compress a picked image in the browser so uploads stay small. */
async function compressWeb(uri: string, maxSide = 1280, quality = 0.72): Promise<string> {
  return new Promise((resolve) => {
    try {
      const img = new (window as any).Image();
      img.onload = () => {
        const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        const ctx = canvas.getContext("2d");
        if (!ctx) return resolve(uri);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL("image/jpeg", quality));
      };
      img.onerror = () => resolve(uri);
      img.src = uri;
    } catch {
      resolve(uri);
    }
  });
}

async function pickPhoto(): Promise<string | null> {
  const res = await ImagePicker.launchImageLibraryAsync({
    mediaTypes: ["images"],
    quality: 0.6,
    base64: Platform.OS !== "web",
    allowsEditing: false,
  });
  if (res.canceled || !res.assets?.length) return null;
  const a = res.assets[0];
  if (Platform.OS === "web") return compressWeb(a.uri);
  if (a.base64) return "data:image/jpeg;base64," + a.base64;
  return null;
}

function SectionTitle({ icon, title, right }: { icon: any; title: string; right?: React.ReactNode }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 10 }}>
      <Ionicons name={icon} size={18} color={colors.gold} />
      <Text style={{ flex: 1, fontWeight: "800", color: colors.onSurface, fontSize: 16 }}>{title}</Text>
      {right}
    </View>
  );
}

function Row({ icon, label, value }: { icon: any; label: string; value?: string | null }) {
  if (!value) return null;
  return (
    <View style={{ flexDirection: "row", gap: 10, alignItems: "flex-start", paddingVertical: 5 }}>
      <Ionicons name={icon} size={17} color={colors.muted} style={{ marginTop: 2 }} />
      <View style={{ flex: 1 }}>
        <Text style={{ color: colors.muted, fontSize: 12 }}>{label}</Text>
        <Text style={{ color: colors.onSurface, fontSize: 15 }}>{value}</Text>
      </View>
    </View>
  );
}

export default function JobScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { buttonColor } = useTheme();
  const { user } = useAuth() as any;
  const locale = localeOf(user);
  const [job, setJob] = useState<any>(null);
  const [quality, setQuality] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState<string>("");
  const [viewer, setViewer] = useState<string | null>(null);
  const [photoKind, setPhotoKind] = useState<"before" | "after">("after");

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const j = await api.get(`/jobs/${id}`);
      setJob(j);
      setErr("");
    } catch (e: any) {
      setErr(e?.message || "Couldn't load this job");
    }
    try {
      setQuality(await api.get(`/jobs/${id}/quality`));
    } catch {
      setQuality(null);
    }
    setLoading(false);
  }, [id]);

  useFocusEffect(useCallback(() => { load(); }, [load]));
  useEffect(() => { if (!msg) return; const t = setTimeout(() => setMsg(""), 4000); return () => clearTimeout(t); }, [msg]);

  const uid = user?.user_id;
  const isAssigned = !!job && (job.assigned_cleaners || []).includes(uid);
  const isManager = !!user && MANAGER_ROLES.includes(user.role) && !!job && (job.poster_id === uid || job.company_id === (user.company_id || uid) || job.poster_id === user.company_id || MANAGER_ROLES.includes(user.role));
  const canEditChecklist = isAssigned || isManager;

  const checklist: any[] = job?.checklist || [];
  const tasks = checklist.filter((i) => !i.photo);
  const photoItems = checklist.filter((i) => i.photo);
  const doneCount = checklist.filter((i) => i.done).length;
  const progress = checklist.length ? Math.round((doneCount / checklist.length) * 100) : 0;

  const toggle = async (item: any) => {
    if (!canEditChecklist || busy) return;
    setBusy(item.id);
    try {
      if (isAssigned) await api.post(`/jobs/${id}/checklist`, { item_id: item.id, done: !item.done });
      else await api.post(`/jobs/${id}/checklist/override`, { item_id: item.id, done: !item.done, note: "Updated by manager" });
      await load();
    } catch (e: any) {
      setErr(e?.message || "Couldn't update the checklist");
    } finally {
      setBusy("");
    }
  };

  const uploadChecklistPhoto = async (item: any) => {
    if (busy) return;
    try {
      const data = await pickPhoto();
      if (!data) return;
      setBusy(item.id);
      if (isAssigned) {
        await api.post(`/jobs/${id}/checklist`, { item_id: item.id, photo_base64: data, done: true });
      } else {
        await api.post(`/jobs/${id}/quality/photos`, { kind: "after", image_base64: data, caption: item.label });
        await api.post(`/jobs/${id}/checklist/override`, { item_id: item.id, done: true, note: "Photo added by manager" });
      }
      setMsg("Photo saved");
      await load();
    } catch (e: any) {
      setErr(e?.message || "Couldn't upload that photo");
    } finally {
      setBusy("");
    }
  };

  const uploadQualityPhoto = async () => {
    if (busy) return;
    try {
      const data = await pickPhoto();
      if (!data) return;
      setBusy("quality");
      await api.post(`/jobs/${id}/quality/photos`, { kind: photoKind, image_base64: data, caption: "" });
      setMsg("Photo proof uploaded");
      await load();
    } catch (e: any) {
      setErr(e?.message || "Couldn't upload that photo");
    } finally {
      setBusy("");
    }
  };

  const live = async (status: "on_my_way" | "started" | "completed") => {
    if (busy) return;
    setBusy(status);
    try {
      await api.post(`/jobs/${id}/live-status`, { status });
      setMsg(status === "on_my_way" ? "Marked on the way" : status === "started" ? "Job started" : "Job completed");
      await load();
    } catch (e: any) {
      setErr(e?.message || "Couldn't update the job");
    } finally {
      setBusy("");
    }
  };

  const crew = useMemo(() => (job?.assigned_cleaners_info || []) as any[], [job]);
  const qualityPhotos: any[] = quality?.photos || [];
  const statusKey = job?.status === "needs_redo" ? "pending" : job?.status;

  return (
    <Screen>
      <Header title={job?.title || "Job"} onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)/jobs"))} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}>
        {loading ? <ActivityIndicator color={colors.gold} style={{ marginTop: 30 }} /> : null}
        {err ? (
          <Card style={{ borderLeftWidth: 4, borderLeftColor: colors.error }}>
            <Text style={{ color: colors.error }}>{err}</Text>
          </Card>
        ) : null}
        {msg ? (
          <Card style={{ borderLeftWidth: 4, borderLeftColor: colors.sageDeep }}>
            <Text style={{ color: colors.sage }}>{msg}</Text>
          </Card>
        ) : null}

        {job ? (
          <>
            <Card style={{ gap: 4 }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 8, marginBottom: 4 }}>
                <Text style={{ fontWeight: "800", fontSize: 18, color: colors.onSurface, flex: 1 }}>{job.title}</Text>
                <StatusPill status={statusKey} small />
              </View>
              <Row icon="sparkles-outline" label="Clean type" value={CLEAN_TYPE_LABEL[job.clean_type] || job.clean_type} />
              <Row icon="person-outline" label="Client" value={job.client_name} />
              <Row icon="location-outline" label="Address" value={job.address} />
              <Row
                icon="calendar-outline"
                label="Scheduled"
                value={[formatDate(job.date, locale), [formatTime(job.start_window_from, locale), formatTime(job.start_window_to, locale)].filter(Boolean).join(" – ")].filter(Boolean).join(" · ")}
              />
              <Row icon="time-outline" label="Estimated duration" value={job.estimated_duration ? `${job.estimated_duration} h` : null} />
              <Row icon="cash-outline" label="Pay rate" value={job.pay_rate ? money(job.pay_rate, locale) + "/hr" : null} />
              <Row icon="navigate-outline" label="Live status" value={job.live_status ? LIVE_LABEL[job.live_status] || job.live_status : null} />
              <Row icon="document-text-outline" label="Client notes" value={job.client_notes} />
              {isManager ? <Row icon="clipboard-outline" label="Manager notes" value={job.manager_notes} /> : null}
            </Card>

            <Card>
              <SectionTitle icon="people-outline" title="Assigned cleaners" />
              {crew.length === 0 ? (
                <Text style={{ color: colors.muted }}>No cleaner assigned yet.</Text>
              ) : (
                crew.map((c) => (
                  <Pressable
                    key={c.user_id}
                    onPress={() => (isManager ? router.push(`/employee/${c.user_id}`) : undefined)}
                    style={{ flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 6 }}
                  >
                    <Avatar uri={c.avatar || undefined} name={c.name} size={36} />
                    <View style={{ flex: 1 }}>
                      <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{c.name}</Text>
                      <Text style={{ color: colors.muted, fontSize: 12 }}>{c.completed_count || 0} cleans completed</Text>
                    </View>
                  </Pressable>
                ))
              )}
            </Card>

            <Card testID="job-checklist">
              <SectionTitle
                icon="checkbox-outline"
                title="Checklist"
                right={<Text style={{ color: colors.gold, fontWeight: "800" }}>{doneCount}/{checklist.length}</Text>}
              />
              {checklist.length === 0 ? (
                <Text style={{ color: colors.muted }}>No checklist items for this job.</Text>
              ) : (
                <>
                  <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.surfaceTertiary, overflow: "hidden", marginBottom: 12 }}>
                    <View style={{ width: `${progress}%`, height: 8, backgroundColor: progress === 100 ? colors.sageDeep : colors.gold }} />
                  </View>
                  {tasks.map((item) => (
                    <Pressable
                      key={item.id}
                      onPress={() => toggle(item)}
                      disabled={!canEditChecklist}
                      testID={`checklist-${item.id}`}
                      style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: colors.divider }}
                    >
                      {busy === item.id ? (
                        <ActivityIndicator color={colors.gold} style={{ width: 26 }} />
                      ) : (
                        <Ionicons name={item.done ? "checkmark-circle" : "ellipse-outline"} size={26} color={item.done ? colors.sageDeep : colors.muted} />
                      )}
                      <Text style={{ flex: 1, color: item.done ? colors.muted : colors.onSurface, fontSize: 15, textDecorationLine: item.done ? "line-through" : "none" }}>{item.label}</Text>
                    </Pressable>
                  ))}
                  {!canEditChecklist ? <Text style={{ color: colors.muted, fontSize: 12, marginTop: 8 }}>Only the assigned cleaner or a manager can update this checklist.</Text> : null}
                </>
              )}
            </Card>

            <Card testID="job-photo-proof">
              <SectionTitle
                icon="camera-outline"
                title="Photo proof"
                right={<Text style={{ color: colors.gold, fontWeight: "800" }}>{photoItems.filter((p) => p.photo_base64).length + qualityPhotos.length}</Text>}
              />
              {photoItems.map((item) => (
                <View key={item.id} style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.divider }}>
                  {item.photo_base64 ? (
                    <Pressable onPress={() => setViewer(imgSrc(item.photo_base64) || null)}>
                      <Image source={{ uri: imgSrc(item.photo_base64) }} style={{ width: 64, height: 64, borderRadius: 10, backgroundColor: colors.surfaceTertiary }} resizeMode="cover" />
                    </Pressable>
                  ) : (
                    <View style={{ width: 64, height: 64, borderRadius: 10, borderWidth: 1, borderStyle: "dashed", borderColor: colors.borderStrong, alignItems: "center", justifyContent: "center" }}>
                      <Ionicons name="image-outline" size={24} color={colors.muted} />
                    </View>
                  )}
                  <View style={{ flex: 1 }}>
                    <Text style={{ color: colors.onSurface, fontWeight: "600" }}>{item.label}</Text>
                    <Text style={{ color: item.photo_base64 ? colors.sage : colors.muted, fontSize: 12 }}>{item.photo_base64 ? "Photo added" : "Photo required"}</Text>
                  </View>
                  {canEditChecklist ? (
                    <Button
                      title={item.photo_base64 ? "Replace" : "Add photo"}
                      variant="outline"
                      icon="cloud-upload-outline"
                      loading={busy === item.id}
                      onPress={() => uploadChecklistPhoto(item)}
                      style={{ paddingVertical: 8, paddingHorizontal: 12 }}
                    />
                  ) : null}
                </View>
              ))}

              {qualityPhotos.length ? (
                <View style={{ marginTop: 12 }}>
                  <Text style={{ color: colors.muted, fontSize: 12, marginBottom: 8 }}>Before & after photos</Text>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>
                    {qualityPhotos.map((p) => (
                      <Pressable key={p.photo_id} onPress={() => setViewer(imgSrc(p.image_base64) || null)} style={{ width: 96 }}>
                        <Image source={{ uri: imgSrc(p.image_base64) }} style={{ width: 96, height: 96, borderRadius: 10, backgroundColor: colors.surfaceTertiary }} resizeMode="cover" />
                        <Text style={{ color: colors.muted, fontSize: 11, marginTop: 4 }} numberOfLines={1}>
                          {(p.kind === "before" ? "Before" : "After") + (p.caption ? " · " + p.caption : "")}
                        </Text>
                      </Pressable>
                    ))}
                  </View>
                </View>
              ) : null}

              {canEditChecklist ? (
                <View style={{ marginTop: 14, gap: 8 }}>
                  <View style={{ flexDirection: "row", gap: 8 }}>
                    {(["before", "after"] as const).map((k) => (
                      <Pressable
                        key={k}
                        onPress={() => setPhotoKind(k)}
                        style={{ paddingHorizontal: 14, paddingVertical: 7, borderRadius: 18, backgroundColor: photoKind === k ? colors.gold : colors.surfaceSecondary, borderWidth: 1, borderColor: photoKind === k ? colors.gold : colors.border }}
                      >
                        <Text style={{ color: photoKind === k ? colors.onGold : colors.onSurface, fontWeight: "700", fontSize: 13 }}>{k === "before" ? "Before" : "After"}</Text>
                      </Pressable>
                    ))}
                  </View>
                  <Button title="Upload photo proof" icon="cloud-upload-outline" variant="secondary" loading={busy === "quality"} onPress={uploadQualityPhoto} testID="upload-photo-proof" />
                </View>
              ) : null}
              {!photoItems.length && !qualityPhotos.length && !canEditChecklist ? <Text style={{ color: colors.muted }}>No photos yet.</Text> : null}
            </Card>

            <Card>
              <SectionTitle icon="flash-outline" title="Job actions" />
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                <Button title="On my way" icon="navigate-outline" variant="outline" loading={busy === "on_my_way"} onPress={() => live("on_my_way")} style={{ flexGrow: 1 }} />
                <Button title="Start job" icon="play-outline" loading={busy === "started"} onPress={() => live("started")} style={{ flexGrow: 1, backgroundColor: buttonColor }} />
                <Button title="Complete" icon="checkmark-done-outline" variant="secondary" loading={busy === "completed"} onPress={() => live("completed")} style={{ flexGrow: 1 }} />
              </View>
            </Card>
          </>
        ) : null}
      </ScrollView>

      <Modal visible={!!viewer} transparent animationType="fade" onRequestClose={() => setViewer(null)}>
        <Pressable onPress={() => setViewer(null)} style={{ flex: 1, backgroundColor: "rgba(0,0,0,.92)", alignItems: "center", justifyContent: "center", padding: 16 }}>
          {viewer ? <Image source={{ uri: viewer }} style={{ width: "100%", height: "85%" }} resizeMode="contain" /> : null}
          <Text style={{ color: "#fff", marginTop: 12 }}>Tap to close</Text>
        </Pressable>
      </Modal>
    </Screen>
  );
}
