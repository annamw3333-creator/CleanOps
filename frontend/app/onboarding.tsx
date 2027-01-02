import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl, Pressable } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "@/src/api";
import { useAuth } from "@/src/AuthContext";
import { Screen, Header, Card, Button, Input, EmptyState, colors, spacing } from "@/src/components/UI";

export default function OnboardingScreen() {
  const router = useRouter();
  const { user } = useAuth() as any;
  const isOwner = ["company_owner", "owner_cleaner", "business_owner", "admin"].includes(user?.role);
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Record<string, number[]>>({});
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      setErr("");
      const data = await api.get("/onboarding");
      setItems(Array.isArray(data) ? data : []);
    } catch (e: any) {
      setErr(e?.message || "Couldn't load onboarding");
    } finally { setLoading(false); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const complete = async (item: any) => {
    try {
      const res = await api.post(`/onboarding/${item.item_id}/complete`, { answers: answers[item.item_id] || [] });
      setMsg(res?.total ? `Saved. Score ${res.score}/${res.total}.` : "Marked complete.");
      await load();
    } catch (e: any) {
      setErr(e?.message || "Couldn't save progress");
    }
  };

  const create = async () => {
    if (!title.trim()) return;
    setSaving(true); setErr("");
    try {
      await api.post("/onboarding", { title: title.trim(), type: "document", content: content.trim(), questions: [] });
      setTitle(""); setContent("");
      setMsg("Onboarding item added.");
      await load();
    } catch (e: any) {
      setErr(e?.message || "Couldn't add that item");
    } finally { setSaving(false); }
  };

  const done = items.filter((i) => i.completed).length;

  return (
    <Screen>
      <Header title="Onboarding" subtitle={loading ? undefined : `${done} of ${items.length} complete`} onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.gold} />}
      >
        {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
        {msg ? <Text style={{ color: colors.sage }}>{msg}</Text> : null}
        {!loading && items.length === 0 ? (
          <Card><EmptyState icon="school-outline" title="No onboarding items yet" subtitle={isOwner ? "Add a document or quiz for your cleaners." : "Your company hasn't added onboarding yet."} /></Card>
        ) : null}
        {items.map((item) => {
          const expanded = open === item.item_id;
          return (
            <Card key={item.item_id} style={{ gap: 8 }}>
              <Pressable onPress={() => setOpen(expanded ? null : item.item_id)} style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                <Ionicons name={item.completed ? "checkmark-circle" : item.type === "quiz" ? "help-circle-outline" : "document-text-outline"} size={24} color={item.completed ? colors.sageDeep : colors.gold} />
                <View style={{ flex: 1 }}>
                  <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>{item.title}</Text>
                  <Text style={{ color: colors.muted, fontSize: 12 }}>
                    {item.type === "quiz" ? "Quiz" : "Document"}
                    {item.completed ? " · Completed" : ""}
                    {item.score != null && item.total ? ` · Score ${item.score}/${item.total}` : ""}
                  </Text>
                </View>
                <Ionicons name={expanded ? "chevron-up" : "chevron-down"} size={18} color={colors.muted} />
              </Pressable>
              {expanded ? (
                <View style={{ gap: 10 }}>
                  {item.content ? <Text style={{ color: colors.onSurface, lineHeight: 21 }}>{item.content}</Text> : null}
                  {(item.questions || []).map((q: any, qi: number) => (
                    <View key={qi} style={{ gap: 6 }}>
                      <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{qi + 1}. {q.q}</Text>
                      {(q.options || []).map((opt: string, oi: number) => {
                        const picked = (answers[item.item_id] || [])[qi] === oi;
                        return (
                          <Pressable
                            key={oi}
                            onPress={() => setAnswers((prev) => {
                              const next = [...(prev[item.item_id] || [])];
                              next[qi] = oi;
                              return { ...prev, [item.item_id]: next };
                            })}
                            style={{ flexDirection: "row", alignItems: "center", gap: 8, padding: 8, borderRadius: 8, backgroundColor: picked ? colors.surfaceTertiary : "transparent" }}
                          >
                            <Ionicons name={picked ? "radio-button-on" : "radio-button-off"} size={18} color={picked ? colors.gold : colors.muted} />
                            <Text style={{ color: colors.onSurface }}>{opt}</Text>
                          </Pressable>
                        );
                      })}
                    </View>
                  ))}
                  {!item.completed ? <Button title={item.type === "quiz" ? "Submit quiz" : "Mark as read"} variant="secondary" onPress={() => complete(item)} /> : null}
                </View>
              ) : null}
            </Card>
          );
        })}
        {isOwner ? (
          <Card style={{ gap: 8 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 16 }}>Add a document</Text>
            <Input label="Title" value={title} onChangeText={setTitle} placeholder="e.g. Welcome to the team" />
            <Input label="Content" value={content} onChangeText={setContent} multiline placeholder="What should cleaners read?" />
            <Button title="Add onboarding item" variant="secondary" loading={saving} onPress={create} />
          </Card>
        ) : null}
      </ScrollView>
    </Screen>
  );
}
