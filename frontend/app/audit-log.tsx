import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { api } from "@/src/api";
import { useAuth } from "@/src/AuthContext";
import { localeOf, formatDate, formatTime } from "@/src/locale";
import { Screen, Header, Card, EmptyState, colors, spacing } from "@/src/components/UI";

function friendlyDetail(detail: string) {
  return detail
    .replace(/\bjob_[a-z0-9]+\b/gi, "a job")
    .replace(/\buser_[a-z0-9]+\b/gi, "a team member")
    .replace(/\bteam_[a-z0-9]+\b/gi, "a team")
    .replace(/\bconv_[a-z0-9]+\b/gi, "a conversation");
}

function actionLabel(action?: string) {
  if (!action) return "Activity";
  const s = action.replace(/[_-]+/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export default function AuditLogScreen() {
  const router = useRouter();
  const { user } = useAuth() as any;
  const locale = localeOf(user);
  const [rows, setRows] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    try {
      setErr("");
      const data = await api.get("/trust/audit");
      setRows(Array.isArray(data) ? data : []);
    } catch (e: any) {
      setErr(e?.message || "Couldn't load the audit log");
    } finally { setLoading(false); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  return (
    <Screen>
      <Header title="Audit Log" subtitle="Recent account activity" onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.sm, paddingBottom: 60 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.gold} />}
      >
        {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
        {!loading && rows.length === 0 && !err ? (
          <Card><EmptyState icon="shield-checkmark-outline" title="No activity yet" subtitle="Sign-ins and important changes in your company will be listed here." /></Card>
        ) : null}
        {rows.map((r, i) => {
          const when = r.created_at ? new Date(r.created_at) : null;
          const stamp = when && !isNaN(when.getTime())
            ? formatDate(when.toISOString().slice(0, 10), locale) + " · " + formatTime(when.toTimeString().slice(0, 5), locale)
            : "";
          return (
            <Card key={r.audit_id || i} style={{ gap: 4 }}>
              <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{actionLabel(r.action)}</Text>
              {r.detail ? <Text style={{ color: colors.muted }}>{friendlyDetail(String(r.detail))}</Text> : null}
              <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 8 }}>
                <Text style={{ color: colors.gold, fontSize: 12, flex: 1 }} numberOfLines={1}>{r.actor_email || "Team member"}</Text>
                <Text style={{ color: colors.muted, fontSize: 12 }}>{stamp}</Text>
              </View>
            </Card>
          );
        })}
      </ScrollView>
    </Screen>
  );
}
