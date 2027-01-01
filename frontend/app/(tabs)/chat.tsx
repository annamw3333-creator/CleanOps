import React, { useCallback, useState } from "react";
import { Text, ScrollView, RefreshControl, View } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { api } from "@/src/api";
import {
  Screen, Header, Card, EmptyState, colors, spacing,
} from "@/src/components/UI";

function normalizeConversations(data: any): any[] {
  if (Array.isArray(data)) return data;
  if (data && Array.isArray(data.conversations)) return data.conversations;
  return [];
}

function ConversationCard({ convo, onPress }: { convo: any; onPress: () => void }) {
  const title = convo.other?.name || convo.title || "Conversation";
  const preview = convo.last_message || "No messages yet";
  const when = convo.updated_at
    ? String(convo.updated_at).slice(0, 16).replace("T", " ")
    : "";

  return (
    <Card onPress={onPress} style={{ gap: 6 }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <Text style={{ fontSize: 16, fontWeight: "700", color: colors.onSurface, flex: 1 }}>{title}</Text>
        {when ? <Text style={{ color: colors.muted, fontSize: 11 }}>{when}</Text> : null}
      </View>
      <Text style={{ color: colors.muted }} numberOfLines={2}>{preview}</Text>
    </Card>
  );
}

export default function ChatTab() {
  const router = useRouter();
  const [conversations, setConversations] = useState<any[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const data = await api.get("/conversations");
      setConversations(normalizeConversations(data));
    } catch (e: any) {
      setError(e.message || "Failed to load conversations");
      setConversations([]);
    }
  }, []);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  return (
    <Screen>
      <Header title="Chat" subtitle="Your conversations" />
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
        {error ? <Text style={{ color: colors.error }}>{error}</Text> : null}

        {conversations.length === 0 ? (
          <Card>
            <EmptyState
              icon="chatbubbles-outline"
              title="No conversations yet"
              subtitle="Messages with your team will appear here"
            />
          </Card>
        ) : (
          conversations.map((c) => {
            const id = c.conv_id || c.conversation_id || c.id;
            return (
              <ConversationCard
                key={id}
                convo={c}
                onPress={() => router.push(`/chat/${id}`)}
              />
            );
          })
        )}
      </ScrollView>
    </Screen>
  );
}
