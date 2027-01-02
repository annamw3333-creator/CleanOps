import { Stack } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { useEffect, useState } from "react";
import { LogBox, View } from "react-native";
import { StatusBar } from "expo-status-bar";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { useIconFonts } from "@/src/hooks/use-icon-fonts";
import { AuthProvider } from "@/src/AuthContext";
import { ThemeProvider, useTheme } from "@/src/ThemeContext";
import DemoBanner from "@/src/components/DemoBanner";
import PasswordChangeGate from "@/src/components/PasswordChangeGate";
import TrialGate, { TrialBanner } from "@/src/components/TrialGate";
import { colors } from "@/src/theme";

LogBox.ignoreAllLogs(true);
SplashScreen.preventAutoHideAsync().catch(() => {});

/** Absolute failsafe — never leave native splash up more than a few seconds. */
const SPLASH_MAX_MS = 4000;

export default function RootLayout() {
  const [loaded, error] = useIconFonts();
  const [forceReady, setForceReady] = useState(false);

  useEffect(() => {
    if (loaded || error) {
      SplashScreen.hideAsync().catch(() => {});
    }
  }, [loaded, error]);

  useEffect(() => {
    const t = setTimeout(() => {
      setForceReady(true);
      SplashScreen.hideAsync().catch(() => {});
    }, SPLASH_MAX_MS);
    return () => clearTimeout(t);
  }, []);

  if (!loaded && !error && !forceReady) return null;

  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SafeAreaProvider>
        <ThemeProvider>
          <AuthProvider>
            <ThemedShell />
          </AuthProvider>
        </ThemeProvider>
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}

function ThemedShell() {
  const { accent } = useTheme();
  return (
    <View key={accent} style={{ flex: 1, backgroundColor: colors.surface }}>
      <StatusBar style="light" />
      <DemoBanner />
      <PasswordChangeGate />
      <TrialBanner />
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.surface } }}>
        <Stack.Screen name="index" />
        <Stack.Screen name="auth" />
        <Stack.Screen name="change-password" />
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="job/[id]" />
        <Stack.Screen name="chat/[id]" />
        <Stack.Screen name="post-job" options={{ presentation: "modal" }} />
        <Stack.Screen name="employee/[id]" />
        <Stack.Screen name="onboarding" />
        <Stack.Screen name="feedback/[token]" />
        <Stack.Screen name="subscription" options={{ presentation: "modal" }} />
        <Stack.Screen name="privacy" />
        <Stack.Screen name="country-settings" />
        <Stack.Screen name="teams" />
        <Stack.Screen name="operations" />
        <Stack.Screen name="clients" />
        <Stack.Screen name="driver" />
        <Stack.Screen name="live-map" />
        <Stack.Screen name="reconcile" />
        <Stack.Screen name="availability" />
        <Stack.Screen name="schedule-board" />
        <Stack.Screen name="today" />
        <Stack.Screen name="insights" />
        <Stack.Screen name="portal/[token]" />
        <Stack.Screen name="ops-hub" />
        <Stack.Screen name="booking-form" />
        <Stack.Screen name="checklist-templates" />
        <Stack.Screen name="sms-settings" />
        <Stack.Screen name="appearance" />
        <Stack.Screen name="audit-log" />
      </Stack>
      <TrialGate />
    </View>
  );
}
