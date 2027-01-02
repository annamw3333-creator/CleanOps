import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, Pressable } from "react-native";
import { useRouter } from "expo-router";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";
import { useTheme } from "@/src/ThemeContext";

const FONTS = ["System", "Inter", "PoiretOne", "Roboto", "OpenSans", "Montserrat"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export default function AppearanceScreen() {
  const router = useRouter();
  const { theme, applyTheme, refreshTheme, buttonColor, fontFamily } = useTheme();
  const [presets, setPresets] = useState<any[]>([]);
  const [draft, setDraft] = useState(theme);
  const [msg, setMsg] = useState("");
  const [timezone, setTimezone] = useState("America/Edmonton");
  const [windows, setWindows] = useState<any[]>([]);
  const [unlockedNow, setUnlockedNow] = useState<boolean | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const t = await api.get("/company/theme");
        setPresets(t.presets || []);
        if (t.theme) { setDraft(t.theme); applyTheme(t.theme); }
        const w = await api.get("/company/settings/availability-window");
        const cfg = w.availability_unlocked || w;
        setTimezone(cfg.timezone || "America/Edmonton");
        setWindows(Array.isArray(cfg.windows) ? cfg.windows : []);
        setUnlockedNow(typeof w.currently_unlocked === "boolean" ? w.currently_unlocked : null);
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
      const r = await api.patch("/company/settings/availability-window", { timezone, windows });
      if (r?.availability_unlocked) {
        setTimezone(r.availability_unlocked.timezone || timezone);
        setWindows(r.availability_unlocked.windows || windows);
      }
      if (typeof r?.currently_unlocked === "boolean") setUnlockedNow(r.currently_unlocked);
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
            <Input key={k} label={k} value={(draft as any)[k] || ""} onChangeText={(v: string) => setDraft({ ...draft, [k]: v })} />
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
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>Availability unlock window</Text>
          <Text style={{ color: colors.muted, fontSize: 12, marginVertical: 6, fontFamily }}>
            Cleaners can edit their availability only inside these windows. Default: Friday 18:00 to Sunday 23:59, America/Edmonton.
          </Text>
          {unlockedNow != null ? (
            <Text style={{ color: unlockedNow ? colors.sage : colors.muted, marginBottom: 6, fontFamily }}>
              {unlockedNow ? "Availability editing is open right now." : "Availability editing is closed right now."}
            </Text>
          ) : null}
          <Input label="Timezone" value={timezone} onChangeText={setTimezone} />
          {windows.map((w, i) => (
            <View key={i} style={{ gap: 6, marginTop: 8, paddingTop: 8, borderTopWidth: 1, borderTopColor: colors.divider }}>
              <Text style={{ color: colors.onSurface, fontWeight: "700", fontFamily }}>Window {i + 1}</Text>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
                {DAYS.map((d, di) => (
                  <Pressable key={"s" + di} onPress={() => setWindows(windows.map((x, j) => j === i ? { ...x, start_dow: di } : x))}
                    style={{ paddingHorizontal: 8, paddingVertical: 5, borderRadius: 8, backgroundColor: Number(w.start_dow) === di ? buttonColor : colors.surfaceSecondary }}>
                    <Text style={{ color: Number(w.start_dow) === di ? "#fff" : colors.onSurface, fontSize: 12, fontFamily }}>{d}</Text>
                  </Pressable>
                ))}
              </View>
              <Input label="Starts at (HH:MM)" value={String(w.start_time || "")} onChangeText={(v: string) => setWindows(windows.map((x, j) => j === i ? { ...x, start_time: v } : x))} />
              <Text style={{ color: colors.muted, fontSize: 12, fontFamily }}>Ends on</Text>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
                {DAYS.map((d, di) => (
                  <Pressable key={"e" + di} onPress={() => setWindows(windows.map((x, j) => j === i ? { ...x, end_dow: di } : x))}
                    style={{ paddingHorizontal: 8, paddingVertical: 5, borderRadius: 8, backgroundColor: Number(w.end_dow) === di ? buttonColor : colors.surfaceSecondary }}>
                    <Text style={{ color: Number(w.end_dow) === di ? "#fff" : colors.onSurface, fontSize: 12, fontFamily }}>{d}</Text>
                  </Pressable>
                ))}
              </View>
              <Input label="Ends at (HH:MM)" value={String(w.end_time || "")} onChangeText={(v: string) => setWindows(windows.map((x, j) => j === i ? { ...x, end_time: v } : x))} />
              <Button title="Remove window" variant="outline" onPress={() => setWindows(windows.filter((_, j) => j !== i))} />
            </View>
          ))}
          <Button title="Add window" variant="outline" onPress={() => setWindows([...windows, { start_dow: 5, start_time: "18:00", end_dow: 0, end_time: "23:59" }])} style={{ marginTop: 8 }} />
          <Button title="Save window" onPress={saveWindow} style={{ marginTop: 8, backgroundColor: buttonColor }} />
        </Card>
      </ScrollView>
    </Screen>
  );
}
