import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, Pressable } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { getBackendBaseUrl } from "@/src/api";
import { Screen, Card, Button, Input, colors, spacing } from "@/src/components/UI";

export default function FeedbackScreen() {
  const { token } = useLocalSearchParams<{ token: string }>();
  const [info, setInfo] = useState<any>(null);
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [name, setName] = useState("");
  const [err, setErr] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!token) return;
    (async () => {
      try {
        const res = await fetch(`${getBackendBaseUrl()}/api/public/feedback/${token}`);
        if (!res.ok) throw new Error("This feedback link is invalid or has expired.");
        const data = await res.json();
        setInfo(data);
        if (data.submitted) setDone(true);
      } catch (e: any) {
        setErr(e?.message || "Couldn't load this feedback form");
      }
    })();
  }, [token]);

  const submit = async () => {
    if (!rating) { setErr("Please choose a star rating."); return; }
    setBusy(true); setErr("");
    try {
      const res = await fetch(`${getBackendBaseUrl()}/api/public/feedback/${token}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rating, comment, client_name: name }),
      });
      if (!res.ok) throw new Error("Couldn't send your feedback. Please try again.");
      setDone(true);
    } catch (e: any) {
      setErr(e?.message || "Couldn't send your feedback");
    } finally { setBusy(false); }
  };

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60, maxWidth: 560, width: "100%", alignSelf: "center" }}>
        <Text style={{ color: colors.gold, fontWeight: "800", letterSpacing: 1, marginTop: 12 }}>CLEANOPS</Text>
        <Text style={{ color: colors.onSurface, fontSize: 26, fontWeight: "800" }}>How did we do?</Text>
        {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
        {info ? (
          <Card style={{ gap: 4 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "700", fontSize: 16 }}>{info.job_title}</Text>
            {info.address ? <Text style={{ color: colors.muted }}>{info.address}</Text> : null}
            {(info.cleaners || []).length ? <Text style={{ color: colors.muted }}>Cleaned by {info.cleaners.join(", ")}</Text> : null}
          </Card>
        ) : null}
        {done ? (
          <Card><Text style={{ color: colors.sage, fontWeight: "700" }}>Thank you for your feedback.</Text></Card>
        ) : info ? (
          <Card style={{ gap: 10 }}>
            <View style={{ flexDirection: "row", gap: 8 }}>
              {[1, 2, 3, 4, 5].map((n) => (
                <Pressable key={n} onPress={() => setRating(n)} accessibilityLabel={`${n} stars`}>
                  <Ionicons name={rating >= n ? "star" : "star-outline"} size={34} color={colors.gold} />
                </Pressable>
              ))}
            </View>
            <Input label="Your name (optional)" value={name} onChangeText={setName} />
            <Input label="Comments (optional)" value={comment} onChangeText={setComment} multiline />
            <Button title="Send feedback" variant="secondary" loading={busy} onPress={submit} />
          </Card>
        ) : null}
      </ScrollView>
    </Screen>
  );
}
