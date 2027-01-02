import React, { useCallback, useState } from "react";
import { View, Text, ScrollView } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "@/src/api";
import { useAuth } from "@/src/AuthContext";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";

export default function SmsSettingsScreen() {
  const router = useRouter();
  const { user } = useAuth() as any;
  const [status, setStatus] = useState<any>(null);
  const [to, setTo] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setStatus(await api.get("/twilio/status")); }
    catch (e: any) { setErr(e?.message || "Couldn't load SMS settings"); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const sendTest = async () => {
    setBusy(true); setMsg(""); setErr("");
    try {
      await api.post("/twilio/test", { to });
      setMsg("Test message sent.");
    } catch (e: any) {
      setErr(e?.message || "Couldn't send the test message");
    } finally { setBusy(false); }
  };

  const Row = ({ label, ok }: { label: string; ok: boolean }) => (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.divider }}>
      <Ionicons name={ok ? "checkmark-circle" : "close-circle-outline"} size={20} color={ok ? colors.sageDeep : colors.muted} />
      <Text style={{ flex: 1, color: colors.onSurface }}>{label}</Text>
      <Text style={{ color: ok ? colors.sage : colors.muted, fontWeight: "700" }}>{ok ? "Set" : "Missing"}</Text>
    </View>
  );

  return (
    <Screen>
      <Header title="SMS Settings" subtitle="Text message notifications" onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}>
        <Card>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 6 }}>
            <Ionicons name={status?.configured ? "chatbubble-ellipses" : "chatbubble-ellipses-outline"} size={22} color={status?.configured ? colors.sageDeep : colors.gold} />
            <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 16 }}>
              {status ? (status.configured ? "SMS is connected" : "SMS is not set up yet") : "Checking SMS…"}
            </Text>
          </View>
          <Text style={{ color: colors.muted, marginBottom: 6 }}>
            {status?.configured
              ? "Clients and cleaners can receive text updates from CleanOps."
              : "Text messages stay off until the SMS provider is configured on the server."}
          </Text>
          {status ? (
            <>
              <Row label="Account" ok={!!status.has_account_sid} />
              <Row label="Auth token" ok={!!status.has_auth_token} />
              <Row label="Sending number" ok={!!status.has_from_number} />
              {status.from_number ? (
                <Text style={{ color: colors.muted, marginTop: 8 }}>Sending from {status.from_number}</Text>
              ) : null}
            </>
          ) : null}
        </Card>
        {user?.role === "admin" ? (
          <Card style={{ gap: 8 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 16 }}>Send a test message</Text>
            <Input label="Phone number" value={to} onChangeText={setTo} keyboardType="phone-pad" placeholder="e.g. +1 403 555 0100" />
            <Button title="Send test SMS" variant="secondary" loading={busy} disabled={!to.trim()} onPress={sendTest} />
          </Card>
        ) : null}
        {msg ? <Text style={{ color: colors.sage }}>{msg}</Text> : null}
        {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
      </ScrollView>
    </Screen>
  );
}
