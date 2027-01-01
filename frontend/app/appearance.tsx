import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, Pressable } from "react-native";
import { useRouter } from "expo-router";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";
import { useTheme } from "@/src/ThemeContext";

const FONTS = ["System", "Inter", "PoiretOne", "Roboto", "OpenSans", "Montserrat"];

export default function AppearanceScreen() {
  const router = useRouter();
  const { theme, applyTheme, refreshTheme, buttonColor, fontFamily } = useTheme();
  const [presets, setPresets] = useState<any[]>([]);
  const [draft, setDraft] = useState(theme);
  const [msg, setMsg] = useState("");
  const [windowJson, setWindowJson] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const t = await api.get("/company/theme");
        setPresets(t.presets || []);
        if (t.theme) { setDraft(t.theme); applyTheme(t.theme); }
        const w = await api.get("/company/settings/availability-window");
        setWindowJson(JSON.stringify(w.availability_unlocked || w, null, 2));
      } catch (e: any) { setMsg(e.message); }
    })();
  }, []);

  const saveTheme = async () => {
    try {
      const r = await api.patch("/company/theme", draft);
      applyTheme(r.theme || draft);
      setMsg("Theme saved");
      await refreshTheme();
    } catch (e: any) { setMsg(e.message); }
  };

  const saveWindow = async () => {
    try {
      const body = JSON.parse(windowJson);
      await api.patch("/company/settings/availability-window", body);
      setMsg("Availability window saved");
    } catch (e: any) { setMsg(e.message); }
  };

  return (
    <Screen>
      <Header title="Appearance & settings" onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
        {msg ? <Text style={{ color: colors.muted, fontFamily }}>{msg}</Text> : null}
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>Presets</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 8 }}>
            {presets.map((p) => (
              <Pressable key={p.id} onPress={() => setDraft({ ...draft, ...p, preset: p.id })}
                style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: p.primary, borderWidth: draft.preset === p.id ? 2 : 0, borderColor: "#fff" }} />
            ))}
          </View>
        </Card>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, marginBottom: 8, fontFamily }}>Custom colors</Text>
          {(["primary", "secondary", "background", "text", "button"] as const).map((k) => (
            <Input key={k} label={k} value={(draft as any)[k] || ""} onChangeText={(v) => setDraft({ ...draft, [k]: v })} />
          ))}
          <Text style={{ color: colors.muted, marginTop: 8, fontFamily }}>Font</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginVertical: 6 }}>
            {FONTS.map((f) => (
              <Pressable key={f} onPress={() => setDraft({ ...draft, font_family: f })}
                style={{ paddingHorizontal: 10, paddingVertical: 6, borderRadius: 8, backgroundColor: draft.font_family === f ? buttonColor : colors.surfaceSecondary }}>
                <Text style={{ color: draft.font_family === f ? "#fff" : colors.onSurface, fontFamily }}>{f}</Text>
              </Pressable>
            ))}
          </View>
          <Button title="Save theme" onPress={saveTheme} style={{ backgroundColor: buttonColor }} />
        </Card>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>Availability unlock window (JSON)</Text>
          <Text style={{ color: colors.muted, fontSize: 12, marginVertical: 6, fontFamily }}>
            Default: Fri 18:00 → Sun 23:59 America/Edmonton. Cleaners can edit availability only inside this window.
          </Text>
          <Input value={windowJson} onChangeText={setWindowJson} multiline />
          <Button title="Save window" onPress={saveWindow} style={{ marginTop: 8, backgroundColor: buttonColor }} />
        </Card>
      </ScrollView>
    </Screen>
  );
}
