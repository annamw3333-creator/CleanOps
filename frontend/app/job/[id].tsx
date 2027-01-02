import React, { useEffect, useState } from "react";
import { View, Text, ScrollView } from "react-native";
import { useRouter, useLocalSearchParams } from "expo-router";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, colors, spacing } from "@/src/components/UI";
import { useTheme } from "@/src/ThemeContext";
import { useAuth } from "@/src/AuthContext";
import { localeOf, formatDate } from "@/src/locale";

export default function JobScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { buttonColor, fontFamily } = useTheme();
  const [job, setJob] = useState<any>(null);
  const { user } = useAuth();
  const locale = localeOf(user);
  const [msg, setMsg] = useState("");

  const load = async () => {
    try { setJob(await api.get(`/jobs/${id}`)); }
    catch (e: any) { setMsg(e.message); }
  };
  useEffect(() => { if (id) load(); }, [id]);

  const live = async (status: "on_my_way" | "started" | "completed") => {
    try {
      await api.post(`/jobs/${id}/live-status`, { status });
      setMsg(`Marked ${status}`);
      load();
    } catch (e: any) { setMsg(e.message); }
  };

  return (
    <Screen>
      <Header title={job?.title || "Job"} onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
        {msg ? <Text style={{ color: colors.muted, fontFamily }}>{msg}</Text> : null}
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>{job?.title}</Text>
          <Text style={{ color: colors.muted, fontFamily }}>{job?.address}</Text>
          <Text style={{ color: colors.muted, fontFamily }}>{formatDate(job?.date, locale)} · {job?.status} · live: {job?.live_status || "—"}</Text>
        </Card>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, marginBottom: 8, fontFamily }}>Job actions</Text>
          <Button title="On My Way" onPress={() => live("on_my_way")} style={{ backgroundColor: buttonColor }} />
          <Button title="Start job" onPress={() => live("started")} style={{ marginTop: 8, backgroundColor: buttonColor }} />
          <Button title="Complete" onPress={() => live("completed")} style={{ marginTop: 8, backgroundColor: buttonColor }} />
          <Button title="Quality pack" variant="outline" style={{ marginTop: 8 }}
            onPress={() => api.get(`/jobs/${id}/quality`).then(setJob).catch((e) => setMsg(e.message))} />
          <Button title="SMS thread" variant="outline" style={{ marginTop: 8 }}
            onPress={() => api.get(`/jobs/${id}/sms`).then((d) => setMsg(JSON.stringify(d).slice(0, 400))).catch((e) => setMsg(e.message))} />
        </Card>
      </ScrollView>
    </Screen>
  );
}
