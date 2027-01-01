import React from "react";
import {
  View, Text, StyleSheet, Pressable, TextInput, ActivityIndicator,
  Platform, useWindowDimensions, ViewStyle,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { Image } from "expo-image";
import { Ionicons } from "@expo/vector-icons";
import * as Haptics from "expo-haptics";
import { colors, spacing, radius, shadows, iconSizes, statusColors, statusLabels } from "@/src/theme";
import { useTheme } from "@/src/ThemeContext";

export function Screen({ children, style }: { children: React.ReactNode; style?: ViewStyle }) {
  const { width } = useWindowDimensions();
  const wide = Platform.OS === "web" && width >= 768;
  return (
    <SafeAreaView style={[{ flex: 1, backgroundColor: wide ? colors.surfaceTertiary : colors.surface }, style]} edges={["top", "left", "right"]}>
      {wide ? <View style={styles.webColumn}>{children}</View> : children}
    </SafeAreaView>
  );
}

export function Header({ title, subtitle, right, onBack }: { title: string; subtitle?: string; right?: React.ReactNode; onBack?: () => void }) {
  return (
    <View style={styles.header}>
      <View style={{ flexDirection: "row", alignItems: "center", flex: 1 }}>
        {onBack && (
          <Pressable onPress={onBack} style={styles.backBtn} testID="header-back-button" hitSlop={10}>
            <Ionicons name="chevron-back" size={24} color={colors.onSurface} />
          </Pressable>
        )}
        <View style={{ flex: 1 }}>
          <Text style={styles.headerTitle} numberOfLines={1}>{title}</Text>
          {subtitle ? <Text style={styles.headerSubtitle} numberOfLines={1}>{subtitle}</Text> : null}
        </View>
      </View>
      {right}
    </View>
  );
}

export function Button({ title, onPress, variant = "primary", loading, disabled, icon, style, testID }: any) {
  const bg = variant === "primary" ? colors.brand : variant === "secondary" ? colors.gold : "transparent";
  const fg = variant === "primary" ? colors.onBrand : variant === "secondary" ? colors.onGold : colors.brand;
  const border = variant === "outline" ? { borderWidth: 1.5, borderColor: colors.brand } : {};
  const handle = () => { if (!disabled && !loading) { Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {}); onPress(); } };
  return (
    <Pressable onPress={handle} disabled={disabled || loading} testID={testID}
      style={({ pressed }: any) => [styles.btn, { backgroundColor: bg }, border, pressed && styles.pressedBtn, (disabled || loading) && { opacity: 0.5 }, style]}>
      {loading ? <ActivityIndicator color={fg} /> : (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          {icon && <Ionicons name={icon} size={18} color={fg} />}
          <Text style={[styles.btnText, { color: fg }]}>{title}</Text>
        </View>
      )}
    </Pressable>
  );
}

export function Card({ children, style, onPress, testID }: any) {
  if (onPress) {
    return (
      <Pressable onPress={onPress} testID={testID}
        style={({ pressed }: any) => [styles.card, shadows.card, pressed && styles.cardPressed, style]}>
        {children}
      </Pressable>
    );
  }
  return <View testID={testID} style={[styles.card, shadows.card, style]}>{children}</View>;
}

export function Input({ value, onChangeText, placeholder, secureTextEntry, keyboardType, multiline, label, autoCapitalize, testID }: any) {
  return (
    <View style={{ gap: 6 }}>
      {label ? <Text style={styles.inputLabel}>{label}</Text> : null}
      <TextInput
        value={value} onChangeText={onChangeText} placeholder={placeholder} placeholderTextColor={colors.muted}
        secureTextEntry={secureTextEntry} keyboardType={keyboardType} multiline={multiline}
        autoCapitalize={autoCapitalize} testID={testID}
        style={[styles.input, multiline && { height: 90, textAlignVertical: "top" }]}
      />
    </View>
  );
}

export function StatusPill({ status, small }: { status: keyof typeof statusColors; small?: boolean }) {
  const c = statusColors[status] || colors.muted;
  return (
    <View style={[styles.pill, { backgroundColor: c + "22", borderColor: c }, small && { paddingVertical: 2, paddingHorizontal: 8 }]}>
      <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: c }} />
      <Text style={[styles.pillText, { color: c }, small && { fontSize: 11 }]}>{statusLabels[status] || status}</Text>
    </View>
  );
}

export function Avatar({ uri, name, size = 40 }: { uri?: string; name?: string; size?: number }) {
  if (uri) return <Image source={{ uri }} style={{ width: size, height: size, borderRadius: size / 2 }} contentFit="cover" />;
  const initials = (name || "?").split(" ").map(w => w[0]).slice(0, 2).join("").toUpperCase();
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: colors.brand, alignItems: "center", justifyContent: "center" }}>
      <Text style={{ color: colors.onBrand, fontWeight: "700", fontSize: size * 0.36 }}>{initials}</Text>
    </View>
  );
}

export function EmptyState({ icon, title, subtitle, actionLabel, onAction, testID }: any) {
  return (
    <View style={styles.empty}>
      <View style={styles.emptyIcon}><Ionicons name={icon} size={iconSizes.empty} color={colors.brand} /></View>
      <Text style={styles.emptyTitle}>{title}</Text>
      {subtitle ? <Text style={styles.emptySub}>{subtitle}</Text> : null}
      {actionLabel && onAction ? (
        <Pressable onPress={onAction} style={styles.emptyAction} testID={testID}>
          <Text style={styles.emptyActionText}>{actionLabel}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

export function Chip({ label, active, onPress, color, testID }: any) {
  return (
    <Pressable onPress={onPress} testID={testID}
      style={[styles.chip, active ? { backgroundColor: color || colors.brand, borderColor: color || colors.brand } : { backgroundColor: colors.surfaceSecondary, borderColor: colors.border }]}>
      <Text style={[styles.chipText, { color: active ? "#fff" : colors.onSurface }]}>{label}</Text>
    </Pressable>
  );
}

export function AdBanner({ onUpgrade }: { onUpgrade: () => void }) {
  return (
    <Pressable onPress={onUpgrade} style={styles.ad} testID="ad-banner">
      <Text style={styles.adTitle}>Go ad-free with Pro →</Text>
    </Pressable>
  );
}

export function Stars({ value, size = 14 }: { value: number; size?: number }) {
  return (
    <View style={{ flexDirection: "row", gap: 2 }}>
      {[1, 2, 3, 4, 5].map((i) => (
        <Ionicons key={i} name={value >= i ? "star" : "star-outline"} size={size} color={colors.gold} />
      ))}
    </View>
  );
}

export function RatingLabel({ rating, count, size = 13 }: { rating: number; count: number; size?: number }) {
  if (!count) return <Text style={{ fontSize: size, color: colors.muted }}>No reviews yet</Text>;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}>
      <Ionicons name="star" size={size} color={colors.gold} />
      <Text style={{ fontSize: size, fontWeight: "700", color: colors.onSurface }}>{rating.toFixed(1)}</Text>
      <Text style={{ fontSize: size - 1, color: colors.muted }}>({count})</Text>
    </View>
  );
}

export { colors, spacing, radius };

const styles = StyleSheet.create({
  webColumn: { flex: 1, width: "100%", maxWidth: 760, alignSelf: "center", backgroundColor: colors.surface, borderLeftWidth: 1, borderRightWidth: 1, borderColor: colors.border },
  header: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: spacing.lg, paddingTop: spacing.md, paddingBottom: spacing.md },
  backBtn: { marginRight: spacing.sm, width: 32, height: 32, alignItems: "center", justifyContent: "center" },
  headerTitle: { fontSize: 24, fontWeight: "800", color: colors.onSurface, letterSpacing: -0.5 },
  headerSubtitle: { fontSize: 13, color: colors.muted, marginTop: 2 },
  btn: { height: 52, borderRadius: radius.md, alignItems: "center", justifyContent: "center", paddingHorizontal: spacing.lg },
  pressedBtn: { transform: [{ scale: 0.97 }], opacity: 0.92 },
  btnText: { fontSize: 16, fontWeight: "700" },
  card: { backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, padding: 18, borderWidth: 1, borderColor: colors.divider },
  cardPressed: { transform: [{ scale: 0.985 }], opacity: 0.96 },
  inputLabel: { fontSize: 13, fontWeight: "600", color: colors.onSurface },
  input: { backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, borderRadius: radius.md, paddingHorizontal: spacing.md, height: 50, fontSize: 15, color: colors.onSurface },
  pill: { flexDirection: "row", alignItems: "center", gap: 6, paddingVertical: 4, paddingHorizontal: 10, borderRadius: radius.pill, borderWidth: 1, alignSelf: "flex-start" },
  pillText: { fontSize: 12, fontWeight: "700" },
  empty: { alignItems: "center", justifyContent: "center", padding: spacing["2xl"], gap: spacing.sm },
  emptyIcon: { width: 60, height: 60, borderRadius: 30, backgroundColor: colors.sage, alignItems: "center", justifyContent: "center" },
  emptyTitle: { fontSize: 17, fontWeight: "700", color: colors.onSurface, textAlign: "center" },
  emptySub: { fontSize: 14, color: colors.muted, textAlign: "center" },
  emptyAction: { backgroundColor: colors.brand, paddingVertical: 10, paddingHorizontal: 18, borderRadius: radius.pill },
  emptyActionText: { fontSize: 14, fontWeight: "700", color: colors.onBrand },
  chip: { height: 36, paddingHorizontal: 16, borderRadius: radius.pill, borderWidth: 1, alignItems: "center", justifyContent: "center" },
  chipText: { fontSize: 13, fontWeight: "600" },
  ad: { backgroundColor: colors.surfaceTertiary, borderRadius: radius.md, padding: spacing.md, borderWidth: 1, borderColor: colors.border, borderStyle: "dashed" },
  adTitle: { fontSize: 14, fontWeight: "700", color: colors.brand },
});
