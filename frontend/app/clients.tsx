import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl, TextInput } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "@/src/api";
import { Screen, Header, Card, EmptyState, Avatar, Chip, colors, spacing } from "@/src/components/UI";

const TYPE_LABEL: Record<string, string> = { standard: "Standard clean", deep: "Deep clean", airbnb: "Guest turnover", move_out: "Move-out clean" };

export default function ClientsScreen() {
  const router = useRouter();
  const [clients, setClients] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError("");
      const data = await api.get("/clients");
      setClients(Array.isArray(data) ? data : []);
    } catch (e: any) {
      setError(e?.message || "Couldn't load clients");
    } finally {
      setLoading(false);
    }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const shown = clients
    .filter((c) => !q.trim() || [c.name, ...(c.addresses || [])].join(" ").toLowerCase().includes(q.trim().toLowerCase()))
    .sort((a, b) => String(a.name).localeCompare(String(b.name)));

  return (
    <Screen>
      <Header title="Clients" subtitle={loading ? undefined : `${clients.length} client${clients.length === 1 ? "" : "s"}`} onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.gold} />}
      >
        {error ? <Text style={{ color: colors.error }}>{error}</Text> : null}
        {clients.length > 0 ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: colors.surfaceSecondary, borderRadius: 12, borderWidth: 1, borderColor: colors.border, paddingHorizontal: 12 }}>
            <Ionicons name="search" size={18} color={colors.muted} />
            <TextInput value={q} onChangeText={setQ} placeholder="Search clients or addresses" placeholderTextColor={colors.muted} style={{ flex: 1, color: colors.onSurface, paddingVertical: 10 }} />
          </View>
        ) : null}
        {!loading && clients.length === 0 ? (
          <Card>
            <EmptyState icon="people-outline" title="No clients yet" subtitle="Clients appear here automatically when you create jobs for them." actionLabel="Create a job" onAction={() => router.push("/post-job")} />
          </Card>
        ) : null}
        {shown.map((c) => {
          const expanded = open === c.key;
          return (
            <Card key={c.key} onPress={() => setOpen(expanded ? null : c.key)} style={{ gap: 8 }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
                <Avatar name={c.name} size={42} />
                <View style={{ flex: 1 }}>
                  <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>{c.name}</Text>
                  <Text style={{ color: colors.muted, fontSize: 13 }} numberOfLines={1}>{(c.addresses || [])[0] || "No address on file"}</Text>
                </View>
                <Ionicons name={expanded ? "chevron-up" : "chevron-down"} size={18} color={colors.muted} />
              </View>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
                <Chip label={`${c.job_count} clean${c.job_count === 1 ? "" : "s"}`} />
                <Chip label={`${c.completed || 0} completed`} />
                {c.frequency ? <Chip label={c.frequency} /> : null}
                {c.clean_type ? <Chip label={TYPE_LABEL[c.clean_type] || c.clean_type} /> : null}
              </View>
              {expanded ? (
                <View style={{ gap: 6, borderTopWidth: 1, borderTopColor: colors.divider, paddingTop: 8 }}>
                  {(c.addresses || []).map((a: string) => (
                    <View key={a} style={{ flexDirection: "row", gap: 8 }}><Ionicons name="location-outline" size={16} color={colors.gold} /><Text style={{ color: colors.onSurface, flex: 1 }}>{a}</Text></View>
                  ))}
                  {c.phone ? <View style={{ flexDirection: "row", gap: 8 }}><Ionicons name="call-outline" size={16} color={colors.gold} /><Text style={{ color: colors.onSurface }}>{c.phone}</Text></View> : null}
                  {c.email ? <View style={{ flexDirection: "row", gap: 8 }}><Ionicons name="mail-outline" size={16} color={colors.gold} /><Text style={{ color: colors.onSurface }}>{c.email}</Text></View> : null}
                  <View style={{ flexDirection: "row", gap: 8 }}><Ionicons name="people-outline" size={16} color={colors.gold} /><Text style={{ color: colors.onSurface, flex: 1 }}>{(c.cleaners || []).length ? "Cleaners: " + c.cleaners.join(", ") : "No cleaner assigned yet"}</Text></View>
                  {c.notes ? <View style={{ flexDirection: "row", gap: 8 }}><Ionicons name="document-text-outline" size={16} color={colors.gold} /><Text style={{ color: colors.onSurface, flex: 1 }}>{c.notes}</Text></View> : null}
                </View>
              ) : null}
            </Card>
          );
        })}
      </ScrollView>
    </Screen>
  );
}
