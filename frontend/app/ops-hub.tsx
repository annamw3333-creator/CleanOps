import React from "react";
import { View, Text, StyleSheet, ScrollView, Pressable } from "react-native";
import { useRouter } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { Screen, Header, Card, colors, spacing } from "@/src/components/UI";

export default function OpsHub() {
  const router = useRouter();
  const sections = [
    { heading: "Operations", tools: [
      { icon: "speedometer-outline", title: "Command Center", route: "/operations" },
      { icon: "calendar-outline", title: "Schedule Board", route: "/schedule-board" },
      { icon: "location-outline", title: "Live Crew Map", route: "/live-map" },
      { icon: "cash-outline", title: "Payroll Reconciliation", route: "/reconcile" },
      { icon: "stats-chart-outline", title: "Insights", route: "/insights" },
    ]},
    { heading: "Growth", tools: [
      { icon: "code-slash-outline", title: "Booking Form", route: "/booking-form" },
      { icon: "list-outline", title: "Checklist Templates", route: "/checklist-templates" },
      { icon: "chatbubbles-outline", title: "SMS Settings", route: "/sms-settings" },
    ]},
    { heading: "People", tools: [
      { icon: "people-circle-outline", title: "Team", route: "/teams" },
      { icon: "people-outline", title: "Clients", route: "/clients" },
      { icon: "sunny-outline", title: "Cleaner Today", route: "/today" },
    ]},
    { heading: "Business", tools: [
      { icon: "color-palette-outline", title: "Brand", route: "/appearance" },
      { icon: "shield-checkmark-outline", title: "Security Log", route: "/audit-log" },
      { icon: "card-outline", title: "Subscription", route: "/subscription" },
    ]},
  ];
  return (
    <Screen>
      <Header title="Ops Management Tools" onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.xl }}>
        {sections.map((sec) => (
          <View key={sec.heading} style={{ gap: spacing.sm }}>
            <Text style={styles.heading}>{sec.heading}</Text>
            <Card style={{ padding: 0 }}>
              {sec.tools.map((t, i) => (
                <Pressable key={t.route} onPress={() => router.push(t.route as any)}
                  style={[styles.row, i > 0 && { borderTopWidth: 1, borderTopColor: colors.divider }]}>
                  <View style={styles.icon}><Ionicons name={t.icon as any} size={20} color={colors.brand} /></View>
                  <Text style={styles.title}>{t.title}</Text>
                  <Ionicons name="chevron-forward" size={20} color={colors.muted} />
                </Pressable>
              ))}
            </Card>
          </View>
        ))}
      </ScrollView>
    </Screen>
  );
}
const styles = StyleSheet.create({
  heading: { fontSize: 13, fontWeight: "800", color: colors.muted, textTransform: "uppercase" },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.md, padding: spacing.md },
  icon: { width: 40, height: 40, borderRadius: 10, backgroundColor: colors.sage, alignItems: "center", justifyContent: "center" },
  title: { flex: 1, fontSize: 15, fontWeight: "700", color: colors.onSurface },
});
