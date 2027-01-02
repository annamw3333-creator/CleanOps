import React, { useEffect, useState } from "react";
import { View, Text, Modal, Pressable, ScrollView, Platform } from "react-native";
import { usePathname, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { useAuth } from "@/src/AuthContext";
import { storage } from "@/src/utils/storage";
import { Button, colors, spacing } from "@/src/components/UI";
import { PlanCards, PrivacyNote, planTexts, useLocale } from "@/src/components/Plans";

const EXEMPT = ["/auth", "/change-password", "/subscription", "/privacy"];

function todayKey() {
  const d = new Date();
  return d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate();
}

// Once per app session (in memory) and at most once per calendar day (stored).
let shownThisSession = false;

export function TrialBanner() {
  const { user } = useAuth();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const pathname = usePathname();
  const trial = (user as any)?.trial;
  if (!user || !trial?.active || EXEMPT.includes(pathname)) return null;
  const n = trial.days_left;
  return (
    <Pressable
      onPress={() => router.push("/subscription")}
      testID="trial-banner"
      style={{ paddingTop: insets.top + 6, paddingBottom: 6, paddingHorizontal: 14, backgroundColor: colors.surfaceTertiary, flexDirection: "row", alignItems: "center", gap: 8 }}
    >
      <Text style={{ flex: 1, color: colors.onSurface, fontSize: 12.5, fontWeight: "600" }}>
        {n} {n === 1 ? "day" : "days"} left in your free trial
      </Text>
      <Text style={{ color: colors.gold, fontSize: 12.5, fontWeight: "800" }}>See plans</Text>
    </Pressable>
  );
}

export default function TrialGate() {
  const { user, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const locale = useLocale();
  const prices = planTexts(locale);
  const trial = (user as any)?.trial;
  const uid = user?.user_id;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!uid || !trial?.show_upgrade_prompt || user?.must_change_password) return;
      if (shownThisSession) return;
      const key = "trial_prompt_" + uid;
      const last = await storage.getItem<string>(key, "");
      if (cancelled || last === todayKey() || shownThisSession) return;
      shownThisSession = true;
      await storage.setItem(key, todayKey());
      if (!cancelled) setOpen(true);
    })();
    return () => { cancelled = true; };
  }, [uid, trial?.show_upgrade_prompt, user?.must_change_password]);

  useEffect(() => { shownThisSession = false; }, [uid]);

  if (!user || user.must_change_password || !trial) return null;

  const goPlans = () => { setOpen(false); router.push("/subscription"); };

  if (trial.expired && !EXEMPT.includes(pathname)) {
    return (
      <View testID="trial-paywall" style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, backgroundColor: colors.surface, zIndex: 1000 }}>
        <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingTop: 56, paddingBottom: 40, maxWidth: 640, width: "100%", alignSelf: "center" }}>
          <Text style={{ color: colors.onSurface, fontSize: 24, fontWeight: "800" }}>Your free trial has ended</Text>
          <Text style={{ color: colors.muted, lineHeight: 21 }}>
            Thank you for trying CleanOps. Your company's data is safe and kept exactly as you left it.
            Choose a plan to pick up right where you stopped.
          </Text>
          <PlanCards onChoose={() => router.push("/subscription")} />
          <PrivacyNote />
          <Button title="Sign out" variant="outline" onPress={async () => { await logout(); router.replace("/auth"); }} />
        </ScrollView>
      </View>
    );
  }

  const n = trial.days_left;
  return (
    <Modal visible={open} transparent animationType="fade" onRequestClose={() => setOpen(false)}>
      <View style={{ flex: 1, backgroundColor: "#000000aa", justifyContent: "center", padding: spacing.lg }}>
        <View testID="trial-upgrade-popup" style={{ backgroundColor: colors.surfaceSecondary, borderRadius: 18, maxHeight: "90%", borderWidth: 1, borderColor: colors.gold }}>
          <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
            <Text style={{ color: colors.gold, fontWeight: "800", fontSize: 13, letterSpacing: 1 }}>YOUR FREE TRIAL</Text>
            <Text style={{ color: colors.onSurface, fontSize: 22, fontWeight: "800" }}>
              {n} {n === 1 ? "day" : "days"} left in your free trial
            </Text>
            <Text style={{ color: colors.muted, lineHeight: 21 }}>
              We hope CleanOps has made running your team a little easier. If you'd like to keep everything
              you've set up, here are our plans — unlimited cleaners on every plan.
            </Text>
            <View style={{ gap: 8 }}>
              <Text style={{ color: colors.onSurface, lineHeight: 20 }}>
                <Text style={{ fontWeight: "800", color: colors.gold }}>Founding Partner</Text> — {prices.founding}. Only for the first 10 companies.
              </Text>
              <Text style={{ color: colors.onSurface, lineHeight: 20 }}>
                <Text style={{ fontWeight: "800" }}>Professional</Text> — {prices.professional}.
              </Text>
              <Text style={{ color: colors.onSurface, lineHeight: 20 }}>
                <Text style={{ fontWeight: "800" }}>Enterprise</Text> — {prices.enterprise}, unlimited everything.
              </Text>
            </View>
            <Button title="Choose a plan" variant="secondary" onPress={goPlans} testID="trial-choose-plan" />
            <Pressable onPress={() => setOpen(false)} testID="trial-dismiss" style={{ alignItems: "center", padding: 8 }}>
              <Text style={{ color: colors.muted, fontWeight: "700" }}>Maybe later</Text>
            </Pressable>
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}
