import React, { useState } from "react";
import { View, Text, ScrollView, Platform } from "react-native";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { getBackendBaseUrl } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";

export default function BookingFormScreen() {
  const router = useRouter();
  const { user } = useAuth() as any;
  const ownerId = user?.user_id || "";
  const origin = Platform.OS === "web" && typeof window !== "undefined" ? window.location.origin : "https://app.clean0ps.com";
  const link = ownerId ? `${origin}/book/${ownerId}` : "";
  const embed = link ? `<iframe src="${link}" width="100%" height="720" style="border:0" title="Book a clean"></iframe>` : "";
  const [copied, setCopied] = useState("");
  const [preview, setPreview] = useState<any>(null);
  const [err, setErr] = useState("");

  const copy = async (value: string, label: string) => {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard) await navigator.clipboard.writeText(value);
      setCopied(label + " copied.");
    } catch {
      setCopied("Copy isn't available in this browser. Select the text instead.");
    }
  };

  const check = async () => {
    setErr("");
    try {
      const res = await fetch(`${getBackendBaseUrl()}/api/public/book/${ownerId}`);
      if (!res.ok) throw new Error("The booking page isn't available for this account.");
      setPreview(await res.json());
    } catch (e: any) {
      setErr(e?.message || "Couldn't check the booking page");
    }
  };

  return (
    <Screen>
      <Header title="Booking Form" subtitle="Let clients request a clean online" onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}>
        <Card style={{ gap: 8 }}>
          <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 16 }}>Your booking link</Text>
          <Text style={{ color: colors.muted }}>Share this link with clients. Requests arrive as new jobs for your company.</Text>
          <Text selectable style={{ color: colors.gold }}>{link || "Sign in to see your booking link."}</Text>
          <Button title="Copy link" variant="secondary" disabled={!link} onPress={() => copy(link, "Link")} />
          <Button title="Check booking page" variant="outline" disabled={!ownerId} onPress={check} />
          {preview ? <Text style={{ color: colors.sage }}>Booking page is live for {preview.owner_name}.</Text> : null}
          {copied ? <Text style={{ color: colors.sage }}>{copied}</Text> : null}
          {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
        </Card>
        <Card style={{ gap: 8 }}>
          <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 16 }}>Embed on your website</Text>
          <Text selectable style={{ color: colors.muted, fontSize: 12 }}>{embed}</Text>
          <Button title="Copy embed code" variant="outline" disabled={!embed} onPress={() => copy(embed, "Embed code")} />
        </Card>
      </ScrollView>
    </Screen>
  );
}
