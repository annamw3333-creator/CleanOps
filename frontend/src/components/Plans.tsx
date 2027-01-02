import React from "react";
import { View, Text } from "react-native";
import { Card, Button, colors, spacing } from "@/src/components/UI";

export const TRIAL_HEADLINE = "Start your free 10-day trial — no card needed";

export const PRIVACY_BLURB =
  "Your data is encrypted in transit and at rest, kept separate from every other company, and the CleanOps team can't view your clients, cleaners or jobs in the app — so your client list and staff stay yours.";

export type Plan = {
  key: "founding" | "professional" | "enterprise";
  name: string;
  price: string;
  lines: string[];
  highlight?: boolean;
};

export const PLANS: Plan[] = [
  {
    key: "founding",
    name: "Founding Partner",
    price: "$10 first month, then $29.99/mo locked in for life",
    lines: ["Only for the first 10 companies", "Unlimited cleaners", "Every feature included"],
    highlight: true,
  },
  {
    key: "professional",
    name: "Professional",
    price: "$10 first month, $29.99/mo for 3 months, then $99/mo",
    lines: ["Unlimited cleaners", "Every feature included"],
  },
  {
    key: "enterprise",
    name: "Enterprise",
    price: "$189/mo",
    lines: ["Unlimited everything", "Unlimited cleaners"],
  },
];

export function PlanCards({ onChoose, busy }: { onChoose: (tier: Plan["key"]) => void; busy?: string | null }) {
  return (
    <View style={{ gap: spacing.md }}>
      {PLANS.map((p) => (
        <Card key={p.key} style={{ gap: 6, borderColor: p.highlight ? colors.gold : colors.border, borderWidth: p.highlight ? 1.5 : 1 }}>
          <Text style={{ color: p.highlight ? colors.gold : colors.onSurface, fontWeight: "800", fontSize: 17 }}>{p.name}</Text>
          <Text style={{ color: colors.onSurface, fontWeight: "600" }}>{p.price}</Text>
          {p.lines.map((l) => (
            <Text key={l} style={{ color: colors.muted, fontSize: 13 }}>• {l}</Text>
          ))}
          <Button
            title={busy === p.key ? "Opening checkout…" : "Choose " + p.name}
            variant={p.highlight ? "secondary" : "primary"}
            onPress={() => onChoose(p.key)}
            loading={busy === p.key}
            style={{ marginTop: 6 }}
          />
        </Card>
      ))}
      <Text style={{ color: colors.muted, fontSize: 12, textAlign: "center" }}>Unlimited cleaners on every plan.</Text>
    </View>
  );
}

export function PrivacyNote() {
  return (
    <View style={{ flexDirection: "row", gap: 8, padding: spacing.md, borderRadius: 12, backgroundColor: colors.surfaceSecondary }}>
      <Text style={{ fontSize: 16 }}>🔒</Text>
      <Text style={{ color: colors.muted, fontSize: 12.5, flex: 1, lineHeight: 18 }}>{PRIVACY_BLURB}</Text>
    </View>
  );
}
