import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, Pressable } from "react-native";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";
import { useTheme } from "@/src/ThemeContext";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function AvailabilityScreen() {
  const router = useRouter();
  const { user } = useAuth() as any;
  const { buttonColor, fontFamily } = useTheme();
  const [days, setDays] = useState<string[]>(user?.availability || []);
  const [unlocked, setUnlocked] = useState<boolean | null>(null);
  const [msg, setMsg] = useState("");
  const [swapJobId, setSwapJobId] = useState("");
  const [toStart, setToStart] = useState("");
  const [toEnd, setToEnd] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const w = await api.get("/company/settings/availability-window");
        setUnlocked(!!w.currently_unlocked);
      } catch { setUnlocked(null); }
    })();
  }, []);

  const toggle = (d: string) => {
    setDays((prev) => (prev.includes(d) ? prev.filter((x) => x !== d) : [...prev, d]));
  };

  const save = async () => {
    try {
      await api.patch(`/team/${user.user_id}/availability`, { availability: days });
      setMsg("Availability saved");
    } catch (e: any) {
      setMsg(e.message || "Locked — managers can still override");
    }
  };

  const requestSwap = async () => {
    try {
      await api.post("/shifts/swap-request", { job_id: swapJobId, reason: "Swap request from app" });
      setMsg("Swap requested — awaiting management approval");
    } catch (e: any) { setMsg(e.message); }
  };

  const requestTimeOff = async () => {
    try {
      await api.post("/time-off", { start_date: toStart, end_date: toEnd, reason: "Time off request" });
      setMsg("Time off requested");
    } catch (e: any) { setMsg(e.message); }
  };

  return (
    <Screen>
      <Header title="Availability" onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>
            Window: {unlocked === null ? "…" : unlocked ? "UNLOCKED" : "LOCKED"}
          </Text>
          <Text style={{ color: colors.muted, marginTop: 6, fontFamily }}>
            Cleaners can self-edit only during the company unlock window (default Fri 18:00–Sun 23:59 America/Edmonton).
          </Text>
        </Card>
        <Card>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {DAYS.map((d) => (
              <Pressable key={d} onPress={() => toggle(d)}
                style={{ paddingHorizontal: 12, paddingVertical: 8, borderRadius: 8, backgroundColor: days.includes(d) ? buttonColor : colors.surfaceSecondary }}>
                <Text style={{ color: days.includes(d) ? "#fff" : colors.onSurface, fontFamily }}>{d}</Text>
              </Pressable>
            ))}
          </View>
          <Button title="Save availability" onPress={save} style={{ marginTop: 12, backgroundColor: buttonColor }} disabled={unlocked === false && user?.role === "cleaner"} />
          {msg ? <Text style={{ color: colors.muted, marginTop: 8, fontFamily }}>{msg}</Text> : null}
        </Card>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>Shift swap</Text>
          <Input label="Job ID" value={swapJobId} onChangeText={setSwapJobId} />
          <Button title="Request swap" onPress={requestSwap} style={{ marginTop: 8, backgroundColor: buttonColor }} />
        </Card>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>Time off</Text>
          <Input label="Start (YYYY-MM-DD)" value={toStart} onChangeText={setToStart} />
          <Input label="End (YYYY-MM-DD)" value={toEnd} onChangeText={setToEnd} />
          <Button title="Request time off" onPress={requestTimeOff} style={{ marginTop: 8, backgroundColor: buttonColor }} />
        </Card>
      </ScrollView>
    </Screen>
  );
}
