import React, { useState, useEffect } from "react";
import { View, Text, StyleSheet, ScrollView, KeyboardAvoidingView, Platform, Pressable } from "react-native";
import { useRouter, useLocalSearchParams } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { LinearGradient } from "expo-linear-gradient";
import { useAuth } from "@/src/AuthContext";
import { api } from "@/src/api";
import { Button, Input, colors, spacing, radius } from "@/src/components/UI";
import { PrivacyNote, TRIAL_HEADLINE } from "@/src/components/Plans";
import { CountryPicker } from "@/src/components/CountryPicker";
import { guessCountry, browserTimezone, defaultLocale, CountryCode } from "@/src/locale";

const ROLES = [
  { key: "cleaner", label: "Cleaner", desc: "Find jobs & log hours" },
  { key: "company_owner", label: "Company Owner", desc: "Manage teams & jobs" },
  { key: "owner_cleaner", label: "Owner + Cleaner", desc: "Post and take jobs" },
  { key: "client", label: "Homeowner / Landlord", desc: "Post cleaning jobs" },
];

export default function Auth() {
  const { login, register, loginWithGoogle, loginAsGuest, guestEnabled, oauthEnabled } = useAuth();
  const router = useRouter();
  const params = useLocalSearchParams<{ set_password?: string }>();
  const [mode, setMode] = useState<"login" | "register" | "setpw">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("cleaner");
  const [country, setCountry] = useState<CountryCode>("CA");
  const [companyName, setCompanyName] = useState("");
  useEffect(() => { setCountry(guessCountry()); }, []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [inviteToken, setInviteToken] = useState(String(params.set_password || ""));
  useEffect(() => { if (params.set_password) setMode("setpw"); }, [params.set_password]);

  const submit = async () => {
    setError(""); setLoading(true);
    try {
      if (mode === "setpw") {
        await api.post("/auth/set-password", { token: inviteToken, password });
        setMode("login"); setError("Password set — sign in now"); setPassword("");
      } else if (mode === "login") { const u: any = await login(email.trim(), password); router.replace(u?.must_change_password ? "/change-password" : "/(tabs)"); }
      else { await register(email.trim(), password, name.trim(), role, { country, timezone: browserTimezone() || defaultLocale(country).timezone, company_name: companyName.trim() || undefined }); router.replace("/(tabs)"); }
    } catch (e: any) { setError(e.message || "Something went wrong"); }
    finally { setLoading(false); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={styles.hero}>
        <LinearGradient colors={["#0A192Fcc", "#0A192F"]} style={StyleSheet.absoluteFill as any} />
        <View style={{ padding: spacing.xl }}>
          <Text style={styles.brand}>CleanOps</Text>
          <Text style={styles.tagline}>Cleaning operations hub</Text>
        </View>
      </View>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
          <View style={{ padding: spacing.md, borderRadius: radius.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.gold }} testID="trial-headline">
            <Text style={{ color: colors.gold, fontWeight: "800", textAlign: "center" }}>{TRIAL_HEADLINE}</Text>
            <Text style={{ color: colors.muted, textAlign: "center", fontSize: 12, marginTop: 4 }}>Full access to every feature for 10 days.</Text>
          </View>
          {mode !== "setpw" && (
            <View style={styles.tabs}>
              <Pressable onPress={() => setMode("login")} style={[styles.tab, mode === "login" && styles.tabActive]}><Text style={{ color: colors.onSurface, fontWeight: "700" }}>Sign In</Text></Pressable>
              <Pressable onPress={() => setMode("register")} style={[styles.tab, mode === "register" && styles.tabActive]}><Text style={{ color: colors.onSurface, fontWeight: "700" }}>Start free trial</Text></Pressable>
            </View>
          )}
          {mode === "register" && (
            <>
              <Input label="Full Name" value={name} onChangeText={setName} />
              {(role === "company_owner" || role === "owner_cleaner") ? (
                <Input label="Company name" value={companyName} onChangeText={setCompanyName} />
              ) : null}
              <CountryPicker value={country} onChange={setCountry} />
              {ROLES.map((r) => (
                <Pressable key={r.key} onPress={() => setRole(r.key)} style={[styles.role, role === r.key && { borderColor: colors.brand }]}>
                  <Text style={{ fontWeight: "700", color: colors.onSurface }}>{r.label}</Text>
                  <Text style={{ color: colors.muted, fontSize: 12 }}>{r.desc}</Text>
                </Pressable>
              ))}
            </>
          )}
          {mode === "setpw" ? (
            <>
              <Input label="Invite token" value={inviteToken} onChangeText={setInviteToken} />
              <Input label="New password" value={password} onChangeText={setPassword} secureTextEntry />
            </>
          ) : (
            <>
              <Input label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" />
              <Input label="Password" value={password} onChangeText={setPassword} secureTextEntry />
            </>
          )}
          {error ? <Text style={{ color: colors.error, textAlign: "center" }}>{error}</Text> : null}
          <Button title={mode === "setpw" ? "Set password" : mode === "login" ? "Sign In" : "Start your free 10-day trial"} onPress={submit} loading={loading} />
          {oauthEnabled && mode !== "setpw" ? (
            <Button title="Continue with Google (demo)" variant="outline" onPress={async () => {
              try { await loginWithGoogle(role); router.replace("/(tabs)"); } catch (e: any) { setError(e.message); }
            }} />
          ) : null}
          <PrivacyNote />
          {guestEnabled && mode !== "setpw" ? (
            <Pressable onPress={async () => { try { await loginAsGuest(); router.replace("/(tabs)"); } catch (e: any) { setError(e.message); } }}>
              <Text style={{ color: colors.brand, textAlign: "center", fontWeight: "700", textDecorationLine: "underline" }}>View Live Demo</Text>
            </Pressable>
          ) : null}
        </ScrollView>
      </KeyboardAvoidingView>
    </View>
  );
}
const styles = StyleSheet.create({
  hero: { height: 180, justifyContent: "flex-end", backgroundColor: "#0A192F" },
  brand: { fontSize: 30, fontWeight: "800", color: "#fff" },
  tagline: { color: "#ffffffcc" },
  tabs: { flexDirection: "row", backgroundColor: colors.surfaceTertiary, borderRadius: radius.md, padding: 4 },
  tab: { flex: 1, height: 40, alignItems: "center", justifyContent: "center", borderRadius: radius.sm },
  tabActive: { backgroundColor: colors.surfaceSecondary },
  role: { padding: spacing.md, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.border },
});
