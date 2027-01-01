import React, { useState } from "react";
import { View, Text, ScrollView, KeyboardAvoidingView, Platform } from "react-native";
import { useRouter, useLocalSearchParams } from "expo-router";
import { LinearGradient } from "expo-linear-gradient";
import { useAuth } from "@/src/AuthContext";
import { Button, Input, colors, spacing, radius } from "@/src/components/UI";

/** Same policy as the backend: at least 10 characters, including a letter and a number. */
function validateNewPassword(pw: string): string | null {
  if (!pw || pw.length < 10) return "Password must be at least 10 characters";
  if (!/[A-Za-z]/.test(pw) || !/[0-9]/.test(pw)) return "Password must include letters and numbers";
  return null;
}

export default function ChangePassword() {
  const { user, changePassword, logout } = useAuth();
  const router = useRouter();
  const params = useLocalSearchParams<{ voluntary?: string }>();
  const forced = !!user?.must_change_password;
  const voluntary = params.voluntary === "1" && !forced;

  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  const submit = async () => {
    setError("");
    if (!current) { setError("Enter your current password"); return; }
    const policy = validateNewPassword(next);
    if (policy) { setError(policy); return; }
    if (next !== confirm) { setError("New passwords do not match"); return; }
    if (next === current) { setError("New password must be different from the current password"); return; }
    setLoading(true);
    try {
      await changePassword(current, next);
      setDone(true);
      if (voluntary) {
        setTimeout(() => (router.canGoBack() ? router.back() : router.replace("/(tabs)")), 900);
      } else {
        router.replace("/(tabs)");
      }
    } catch (e: any) {
      setError(e?.message || "Could not change password");
    } finally {
      setLoading(false);
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={styles.hero}>
        <LinearGradient colors={["#0A192Fcc", "#0A192F"]} style={StyleSheetAbsolute} />
        <View style={{ padding: spacing.xl }}>
          <Text style={styles.brand}>CleanOps</Text>
          <Text style={styles.tagline}>{forced ? "Set your own password" : "Change password"}</Text>
        </View>
      </View>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }} keyboardShouldPersistTaps="handled">
          {forced ? (
            <View style={styles.notice}>
              <Text style={{ color: colors.onSurface, fontWeight: "700" }}>You're signed in with a temporary password.</Text>
              <Text style={{ color: colors.muted, marginTop: 4 }}>
                For security, please choose a new password before continuing{user?.email ? ` (${user.email})` : ""}.
              </Text>
            </View>
          ) : null}
          <Input label={forced ? "Temporary password" : "Current password"} value={current} onChangeText={setCurrent} secureTextEntry autoCapitalize="none" testID="change-password-current" />
          <Input label="New password" value={next} onChangeText={setNext} secureTextEntry autoCapitalize="none" placeholder="At least 10 characters, letters and numbers" testID="change-password-new" />
          <Input label="Confirm new password" value={confirm} onChangeText={setConfirm} secureTextEntry autoCapitalize="none" testID="change-password-confirm" />
          {error ? <Text style={{ color: colors.error, textAlign: "center" }}>{error}</Text> : null}
          {done ? <Text style={{ color: colors.success, textAlign: "center" }}>Password changed</Text> : null}
          <Button title="Save new password" onPress={submit} loading={loading} testID="change-password-submit" />
          {voluntary ? (
            <Button title="Cancel" variant="outline" onPress={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
          ) : (
            <Button title="Sign out" variant="outline" icon="log-out-outline" onPress={async () => { await logout(); router.replace("/auth"); }} />
          )}
        </ScrollView>
      </KeyboardAvoidingView>
    </View>
  );
}

const StyleSheetAbsolute = { position: "absolute" as const, top: 0, left: 0, right: 0, bottom: 0 };
const styles = {
  hero: { height: 180, justifyContent: "flex-end" as const, backgroundColor: "#0A192F" },
  brand: { fontSize: 30, fontWeight: "800" as const, color: "#fff" },
  tagline: { color: "#ffffffcc" },
  notice: { backgroundColor: colors.surfaceSecondary, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, padding: spacing.md },
};
