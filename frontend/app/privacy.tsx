import React from "react";
import { Text, ScrollView } from "react-native";
import { useRouter } from "expo-router";
import { Screen, Header, Card, colors, spacing } from "@/src/components/UI";
import { PrivacyNote, PRIVACY_BLURB } from "@/src/components/Plans";

export default function PrivacyScreen() {
  const router = useRouter();
  return (
    <Screen>
      <Header title="Privacy" subtitle="How your company's data is protected" onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
        <PrivacyNote />
        <Card style={{ gap: spacing.sm }}>
          <Text style={{ color: colors.onSurface, fontWeight: "700" }}>What this means</Text>
          <Text style={{ color: colors.muted, lineHeight: 20 }}>
            • Encrypted in transit: connections to CleanOps use HTTPS/TLS.{"\n"}
            • Encrypted at rest: the database stores your data encrypted.{"\n"}
            • Kept separate: each company's clients, cleaners, jobs, schedules, photos, payroll and notes are only available to that company's own admins and team.{"\n"}
            • The CleanOps team can't view your clients, cleaners or jobs in the app. Platform operations only see company name, account status, plan and billing, user counts, and sign-in records.
          </Text>
        </Card>
      </ScrollView>
    </Screen>
  );
}
