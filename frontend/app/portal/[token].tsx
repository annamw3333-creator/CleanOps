import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, StyleSheet } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Button, Input, colors, spacing, radius } from "@/src/components/UI";

const BASE = (process.env.EXPO_PUBLIC_BACKEND_URL || "http://localhost:8000").replace(/\/$/, "");

export default function ClientPortal() {
  const { token } = useLocalSearchParams<{ token: string }>();
  const [data, setData] = useState<any>(null);
  const [date, setDate] = useState("");
  const [tip, setTip] = useState("0");
  const [msg, setMsg] = useState("");
  const load = async () => { const r = await fetch(`${BASE}/api/public/portal/${token}`); setData(await r.json()); };
  useEffect(() => { load(); }, [token]);
  const brand = data?.brand?.company_color || colors.brand;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ padding: spacing.xl, gap: spacing.md, maxWidth: 560, alignSelf: "center", width: "100%" }}>
      <View style={[styles.hero, { backgroundColor: brand }]}>
        <Text style={styles.brandName}>{data?.brand?.company_name || "CleanOps"}</Text>
        <Text style={styles.sub}>Client portal — book · reschedule · pay · tip</Text>
      </View>
      {data && (
        <>
          <Text style={styles.title}>{data.title}</Text>
          <Text style={styles.meta}>{data.address}</Text>
          <Text style={styles.meta}>{data.date} · {data.start_window_from}–{data.start_window_to}</Text>
          <Input label="Reschedule date (YYYY-MM-DD)" value={date} onChangeText={setDate} />
          <Button title="Request reschedule" onPress={async () => {
            await fetch(`${BASE}/api/public/portal/${token}/reschedule`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ date, start_window_from: data.start_window_from, start_window_to: data.start_window_to }) });
            setMsg("Reschedule requested"); await load();
          }} />
          <Input label="Tip (cents)" value={tip} onChangeText={setTip} keyboardType="numeric" />
          <Button title="Save tip" variant="secondary" onPress={async () => {
            await fetch(`${BASE}/api/public/portal/${token}/tip`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tip_cents: parseInt(tip || "0", 10) }) });
            setMsg("Tip saved"); await load();
          }} />
          <Button title="Pay now" onPress={async () => {
            const r = await fetch(`${BASE}/api/public/portal/${token}/pay`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
            const j = await r.json();
            if (j.url && typeof window !== "undefined") (window as any).location.href = j.url;
            else setMsg(j.url || JSON.stringify(j));
          }} />
          {msg ? <Text style={{ color: colors.gold }}>{msg}</Text> : null}
        </>
      )}
    </ScrollView>
  );
}
const styles = StyleSheet.create({
  hero: { borderRadius: radius.lg, padding: spacing.xl },
  brandName: { color: "#fff", fontSize: 28, fontWeight: "800" },
  sub: { color: "#ffffffcc", marginTop: 4 },
  title: { fontSize: 22, fontWeight: "800", color: colors.onSurface },
  meta: { color: colors.muted },
});
