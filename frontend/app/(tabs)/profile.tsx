import React from "react";
import { Text, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import {
  Screen, Header, Card, Button, colors, spacing,
} from "@/src/components/UI";

function roleLabel(role?: string) {
  if (!role) return "—";
  return role.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function ProfileTab() {
  const { user, logout } = useAuth();
  const router = useRouter();

  return (
    <Screen>
      <Header title="Profile" subtitle="Account & settings" />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 100 }}>
        <Card style={{ gap: spacing.sm }}>
          <Text style={{ fontSize: 20, fontWeight: "700", color: colors.onSurface }}>
            {user?.name || "User"}
          </Text>
          <Text style={{ color: colors.muted }}>{user?.email || "—"}</Text>
          <View style={{ flexDirection: "row", gap: 8, marginTop: 4, flexWrap: "wrap" }}>
            <View
              style={{
                backgroundColor: (colors.brand || "#1A5F7A") + "22",
                paddingHorizontal: 10,
                paddingVertical: 4,
                borderRadius: 12,
              }}
            >
              <Text style={{ color: colors.brand, fontWeight: "600", fontSize: 12 }}>
                {roleLabel(user?.role)}
              </Text>
            </View>
            {user?.company_name ? (
              <View
                style={{
                  backgroundColor: (colors.surfaceSecondary || "#222"),
                  paddingHorizontal: 10,
                  paddingVertical: 4,
                  borderRadius: 12,
                }}
              >
                <Text style={{ color: colors.onSurface, fontWeight: "600", fontSize: 12 }}>
                  {user.company_name}
                </Text>
              </View>
            ) : null}
          </View>
        </Card>

        <Text style={{ fontSize: 16, fontWeight: "700", color: colors.onSurface, marginTop: spacing.sm }}>
          Settings
        </Text>
        <Button title="Appearance" icon="color-palette-outline" variant="outline" onPress={() => router.push("/appearance")} />
        <Button title="Subscription" icon="card-outline" variant="outline" onPress={() => router.push("/subscription")} />
        <Button title="Availability" icon="calendar-outline" variant="outline" onPress={() => router.push("/availability")} />
        <Button title="Country & region" icon="globe-outline" variant="outline" onPress={() => router.push("/country-settings")} />
        <Button title="Privacy" icon="shield-checkmark-outline" variant="outline" onPress={() => router.push("/privacy")} />
        <Button title="Change password" icon="key-outline" variant="outline" onPress={() => router.push("/change-password?voluntary=1")} />

        <Button
          title="Sign out"
          variant="outline"
          icon="log-out-outline"
          onPress={async () => {
            await logout();
            router.replace("/auth");
          }}
        />
      </ScrollView>
    </Screen>
  );
}
