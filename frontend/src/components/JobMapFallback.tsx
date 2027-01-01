import React from "react";
import { View, Text, Pressable, ScrollView } from "react-native";
import { colors, spacing, radius } from "@/src/theme";

export default function JobMapFallback({ jobs = [], onSelect }: any) {
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ padding: spacing.lg, gap: spacing.sm }}>
      <Text style={{ color: colors.muted, marginBottom: spacing.sm }}>Map unavailable — list view</Text>
      {jobs.map((j: any) => (
        <Pressable key={j.job_id} onPress={() => onSelect?.(j)} style={{ backgroundColor: colors.surfaceSecondary, padding: spacing.md, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border }}>
          <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{j.title}</Text>
          <Text style={{ color: colors.muted }}>{j.address}</Text>
        </Pressable>
      ))}
    </ScrollView>
  );
}
