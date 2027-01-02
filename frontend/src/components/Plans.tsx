import React from "react";
import { View, Text } from "react-native";
import { Card, Button, colors, spacing } from "@/src/components/UI";
import { useAuth } from "@/src/AuthContext";
import { localeOf, defaultLocale, guessCountry, planPrice, Locale } from "@/src/locale";

export const TRIAL_HEADLINE = "Start your free 10-day trial — no card needed";

export const PRIVACY_BLURB =
  "Your data is encrypted in transit and at rest and kept separate from every other company. The CleanOps team only sees your company name and overall usage numbers — never your clients', cleaners' or jobs' details — so your client list and staff stay yours.";

export function useLocale(): Locale {
  const { user } = useAuth() as any;
  if (user) return localeOf(user);
  return defaultLocale(guessCountry());
}

export function planTexts(locale: Locale) {
  const p = (n: number) => planPrice(n, locale);
  return {
    founding: p(10) + " first month, then " + p(29.99) + "/mo locked in for life",
    professional: p(10) + " first month, " + p(29.99) + "/mo for 3 months, then " + p(99) + "/mo",
    enterprise: p(189) + "/mo",
  };
}

export type Plan = {
  key: "founding" | "professional" | "enterprise";
  name: string;
  priceKey: "founding" | "professional" | "enterprise";
  lines: string[];
  highlight?: boolean;
};

export const PLANS: Plan[] = [
  {
    key: "founding",
    name: "Founding Partner",
    priceKey: "founding" as const,
    lines: ["Only for the first 10 companies", "Unlimited cleaners", "Every feature included"],
    highlight: true,
  },
  {
    key: "professional",
    name: "Professional",
    priceKey: "professional" as const,
    lines: ["Unlimited cleaners", "Every feature included"],
  },
  {
    key: "enterprise",
    name: "Enterprise",
    priceKey: "enterprise" as const,
    lines: ["Unlimited everything", "Unlimited cleaners"],
  },
];

export function PlanCards({ onChoose, busy }: { onChoose: (tier: Plan["key"]) => void; busy?: string | null }) {
  const locale = useLocale();
  const prices = planTexts(locale);
  return (
    <View style={{ gap: spacing.md }}>
      {PLANS.map((p) => (
        <Card key={p.key} style={{ gap: 6, borderColor: p.highlight ? colors.gold : colors.border, borderWidth: p.highlight ? 1.5 : 1 }}>
          <Text style={{ color: p.highlight ? colors.gold : colors.onSurface, fontWeight: "800", fontSize: 17 }}>{p.name}</Text>
          <Text style={{ color: colors.onSurface, fontWeight: "600" }}>{prices[p.priceKey]}</Text>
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
