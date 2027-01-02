import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, Pressable } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { getBackendBaseUrl } from "@/src/api";
import { Screen, Card, Button, Input, colors, spacing } from "@/src/components/UI";

const TYPE_LABEL: Record<string, string> = { standard: "Standard clean", deep: "Deep clean", airbnb: "Guest turnover", move_out: "Move-out clean" };

export default function PublicBookScreen() {
  const { owner } = useLocalSearchParams<{ owner: string }>();
  const [info, setInfo] = useState<any>(null);
  const [err, setErr] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ client_name: "", email: "", phone: "", address: "", date: "", clean_type: "standard", notes: "" });

  useEffect(() => {
    if (!owner) return;
    (async () => {
      try {
        const res = await fetch(`${getBackendBaseUrl()}/api/public/book/${owner}`);
        if (!res.ok) throw new Error("This booking page isn't available.");
        setInfo(await res.json());
      } catch (e: any) {
        setErr(e?.message || "Couldn't load the booking page");
      }
    })();
  }, [owner]);

  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const submit = async () => {
    if (!form.client_name.trim() || !form.address.trim() || !form.date.trim()) {
      setErr("Please add your name, address, and preferred date.");
      return;
    }
    setBusy(true); setErr("");
    try {
      const res = await fetch(`${getBackendBaseUrl()}/api/public/book/${owner}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(form),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data?.detail || "Couldn't send the booking request.");
      setDone(data.message || "Booking received! The team will reach out to confirm shortly.");
    } catch (e: any) {
      setErr(e?.message || "Couldn't send the booking request");
    } finally { setBusy(false); }
  };

  const types: string[] = info?.clean_types || ["standard", "deep", "airbnb", "move_out"];

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60, maxWidth: 560, width: "100%", alignSelf: "center" }}>
        <Text style={{ color: colors.gold, fontWeight: "800", letterSpacing: 1, marginTop: 12 }}>CLEANOPS</Text>
        <Text style={{ color: colors.onSurface, fontSize: 26, fontWeight: "800" }}>{info ? `Book with ${info.owner_name}` : "Book a clean"}</Text>
        {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
        {done ? <Card><Text style={{ color: colors.sage, fontWeight: "700" }}>{done}</Text></Card> : null}
        {info && !done ? (
          <Card style={{ gap: 8 }}>
            <Input label="Your name" value={form.client_name} onChangeText={(v: string) => set("client_name", v)} />
            <Input label="Email" value={form.email} onChangeText={(v: string) => set("email", v)} keyboardType="email-address" autoCapitalize="none" />
            <Input label="Phone" value={form.phone} onChangeText={(v: string) => set("phone", v)} keyboardType="phone-pad" />
            <Input label="Address" value={form.address} onChangeText={(v: string) => set("address", v)} />
            <Input label="Preferred date (YYYY-MM-DD)" value={form.date} onChangeText={(v: string) => set("date", v)} placeholder="2027-01-15" />
            <Text style={{ color: colors.muted, fontSize: 12 }}>Clean type</Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
              {types.map((t) => (
                <Pressable key={t} onPress={() => set("clean_type", t)} style={{ paddingHorizontal: 12, paddingVertical: 7, borderRadius: 16, backgroundColor: form.clean_type === t ? colors.gold : colors.surfaceSecondary }}>
                  <Text style={{ color: form.clean_type === t ? colors.onGold : colors.onSurface, fontWeight: "700", fontSize: 13 }}>{TYPE_LABEL[t] || t}</Text>
                </Pressable>
              ))}
            </View>
            <Input label="Notes" value={form.notes} onChangeText={(v: string) => set("notes", v)} multiline />
            <Button title="Request booking" variant="secondary" loading={busy} onPress={submit} />
          </Card>
        ) : null}
      </ScrollView>
    </Screen>
  );
}
