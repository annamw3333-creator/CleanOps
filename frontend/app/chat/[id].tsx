import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, TextInput, KeyboardAvoidingView, Platform } from "react-native";
import { useRouter, useLocalSearchParams, useFocusEffect } from "expo-router";
import { api } from "@/src/api";
import { useAuth } from "@/src/AuthContext";
import { Screen, Header, Button, EmptyState, colors, spacing } from "@/src/components/UI";

export default function ChatDetailScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useAuth() as any;
  const [title, setTitle] = useState("Chat");
  const [messages, setMessages] = useState<any[]>([]);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [sending, setSending] = useState(false);

  const load = useCallback(async () => {
    if (!id) return;
    try {
      setErr("");
      const [convos, msgs] = await Promise.all([
        api.get("/conversations").catch(() => []),
        api.get(`/conversations/${id}/messages`),
      ]);
      const convo = (Array.isArray(convos) ? convos : []).find((c: any) => c.conv_id === id);
      setTitle(convo?.other?.name || "Chat");
      setMessages(Array.isArray(msgs) ? msgs : []);
    } catch (e: any) {
      setErr(e?.message || "Couldn't load this conversation");
    }
  }, [id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const send = async () => {
    if (!text.trim() || !id) return;
    setSending(true);
    try {
      await api.post(`/conversations/${id}/messages`, { text: text.trim() });
      setText("");
      await load();
    } catch (e: any) {
      setErr(e?.message || "Couldn't send that message");
    } finally { setSending(false); }
  };

  return (
    <Screen>
      <Header title={title} onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: 8, paddingBottom: 20 }}>
          {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
          {messages.length === 0 && !err ? <EmptyState icon="chatbubble-outline" title="No messages yet" subtitle="Say hello to start the conversation." /> : null}
          {messages.map((m) => {
            const mine = m.sender_id === user?.user_id;
            const when = m.created_at ? new Date(m.created_at) : null;
            const time = when && !isNaN(when.getTime()) ? when.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "";
            return (
              <View key={m.message_id} style={{ alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "82%", backgroundColor: mine ? colors.gold : colors.surfaceSecondary, borderRadius: 14, paddingHorizontal: 12, paddingVertical: 8 }}>
                <Text style={{ color: mine ? colors.onGold : colors.onSurface }}>{m.text}</Text>
                {time ? <Text style={{ color: mine ? colors.onGold : colors.muted, fontSize: 10, marginTop: 3, opacity: 0.8 }}>{time}</Text> : null}
              </View>
            );
          })}
        </ScrollView>
        <View style={{ flexDirection: "row", gap: 8, padding: spacing.md, borderTopWidth: 1, borderTopColor: colors.border, alignItems: "flex-end" }}>
          <TextInput
            value={text}
            onChangeText={setText}
            placeholder="Write a message"
            placeholderTextColor={colors.muted}
            style={{ flex: 1, color: colors.onSurface, backgroundColor: colors.surfaceSecondary, borderRadius: 12, borderWidth: 1, borderColor: colors.border, paddingHorizontal: 12, paddingVertical: 10 }}
          />
          <Button title="Send" variant="secondary" loading={sending} disabled={!text.trim()} onPress={send} />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}
