import React from "react";
import { View, Text, Pressable, ScrollView } from "react-native";
import { colors, spacing, radius } from "@/src/theme";

export type MapMarker = {
  id: string;
  latitude: number;
  longitude: number;
  kind: "job" | "crew";
  color: string;
  label: string;
  sublabel?: string;
  badge?: string;
  onPress?: () => void;
};


// Native keeps a clean list view (react-native-maps is not bundled into release builds reliably).
export default function LiveFleetMap({ markers = [] }: { markers: MapMarker[]; height?: number; fallbackCenter?: [number, number] }) {
  return (
    <ScrollView style={{ maxHeight: 420, backgroundColor: colors.surface }} contentContainerStyle={{ gap: spacing.sm }}>
      {markers.map((m) => (
        <Pressable key={m.id} onPress={m.onPress} style={{ backgroundColor: colors.surfaceSecondary, padding: spacing.md, borderRadius: radius.md, borderLeftWidth: 4, borderLeftColor: m.color }}>
          <Text style={{ color: colors.onSurface, fontWeight: "700" }}>{m.label}</Text>
          {m.sublabel ? <Text style={{ color: colors.muted }}>{m.sublabel}</Text> : null}
        </Pressable>
      ))}
      {!markers.length ? <View><Text style={{ color: colors.muted }}>Nothing to show on the map yet.</Text></View> : null}
    </ScrollView>
  );
}
