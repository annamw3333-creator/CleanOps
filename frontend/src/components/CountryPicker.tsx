import React, { useEffect, useState } from "react";
import { View, Text, Pressable, Modal, ScrollView } from "react-native";
import { colors, spacing } from "@/src/components/UI";
import { api } from "@/src/api";
import { COUNTRY_NAMES, CountryCode } from "@/src/locale";

export function CountryPicker({ value, onChange, label = "Country" }: { value: CountryCode; onChange: (c: CountryCode) => void; label?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <View>
      <Text style={{ color: colors.muted, marginBottom: 4 }}>{label}</Text>
      <Pressable testID="country-picker" onPress={() => setOpen(true)} style={{ borderWidth: 1.5, borderColor: colors.border, borderRadius: 10, padding: spacing.md }}>
        <Text style={{ color: colors.onSurface, fontWeight: "600" }}>{COUNTRY_NAMES[value]} ▾</Text>
      </Pressable>
      <Modal visible={open} transparent animationType="fade" onRequestClose={() => setOpen(false)}>
        <Pressable onPress={() => setOpen(false)} style={{ flex: 1, backgroundColor: "#000000aa", justifyContent: "center", padding: spacing.lg }}>
          <View style={{ backgroundColor: colors.surfaceSecondary, borderRadius: 14, padding: spacing.md }}>
            {(Object.keys(COUNTRY_NAMES) as CountryCode[]).map((c) => (
              <Pressable key={c} testID={"country-" + c} onPress={() => { onChange(c); setOpen(false); }} style={{ padding: spacing.md }}>
                <Text style={{ color: c === value ? colors.gold : colors.onSurface, fontWeight: "700" }}>{COUNTRY_NAMES[c]}</Text>
              </Pressable>
            ))}
          </View>
        </Pressable>
      </Modal>
    </View>
  );
}

export function RegionPicker({ country, value, onChange }: { country: CountryCode; value: string; onChange: (v: string) => void }) {
  const [regions, setRegions] = useState<{ code: string; name: string }[]>([]);
  const [label, setLabel] = useState("Region");
  const [open, setOpen] = useState(false);
  useEffect(() => {
    api.get("/locale/countries").then((r: any) => {
      const c = (r.countries || []).find((x: any) => x.code === country);
      setRegions(c?.regions || []);
      setLabel(c?.region_label || "Region");
    }).catch(() => {});
  }, [country]);
  return (
    <View>
      <Text style={{ color: colors.muted, marginBottom: 4 }}>{label}</Text>
      <Pressable testID="region-picker" onPress={() => setOpen(true)} style={{ borderWidth: 1.5, borderColor: colors.border, borderRadius: 10, padding: spacing.md }}>
        <Text style={{ color: colors.onSurface }}>{value || "Select " + label.toLowerCase()} ▾</Text>
      </Pressable>
      <Modal visible={open} transparent animationType="fade" onRequestClose={() => setOpen(false)}>
        <Pressable onPress={() => setOpen(false)} style={{ flex: 1, backgroundColor: "#000000aa", justifyContent: "center", padding: spacing.lg }}>
          <View style={{ backgroundColor: colors.surfaceSecondary, borderRadius: 14, padding: spacing.md, maxHeight: "80%" }}>
            <ScrollView>
              {regions.map((r) => (
                <Pressable key={r.code} onPress={() => { onChange(r.name); setOpen(false); }} style={{ padding: spacing.sm }}>
                  <Text style={{ color: colors.onSurface }}>{r.name}</Text>
                </Pressable>
              ))}
            </ScrollView>
          </View>
        </Pressable>
      </Modal>
    </View>
  );
}
