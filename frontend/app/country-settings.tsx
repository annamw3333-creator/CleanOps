import React, { useEffect, useState } from "react";
import { Text, ScrollView, View, Pressable } from "react-native";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, colors, spacing } from "@/src/components/UI";
import { CountryPicker } from "@/src/components/CountryPicker";
import { COUNTRY_NAMES, CountryCode, Locale, formatDate, formatTime, money } from "@/src/locale";

export default function CountrySettings() {
  const router = useRouter();
  const { user, refresh } = useAuth() as any;
  const [loc, setLoc] = useState<Locale | null>(null);
  const [country, setCountry] = useState<CountryCode>("CA");
  const [tz, setTz] = useState("");
  const [zones, setZones] = useState<string[]>([]);
  const [msg, setMsg] = useState("");

  const loadZones = async (c: CountryCode) => {
    try {
      const r = await api.get("/locale/countries");
      const info = (r.countries || []).find((x: any) => x.code === c);
      setZones(info?.timezones || []);
      return info;
    } catch { return null; }
  };

  useEffect(() => {
    api.get("/company/locale").then(async (l: Locale) => {
      setLoc(l); setCountry(l.country); setTz(l.timezone);
      await loadZones(l.country);
    }).catch((e: any) => setMsg(e.message));
  }, []);

  const changeCountry = async (c: CountryCode) => {
    setCountry(c);
    const info = await loadZones(c);
    if (info?.default_timezone) setTz(info.default_timezone);
  };

  const save = async () => {
    setMsg("");
    try {
      const l = await api.patch("/company/locale", { country, timezone: tz });
      setLoc(l);
      if (refresh) await refresh();
      setMsg("Saved.");
    } catch (e: any) { setMsg(e.message); }
  };

  const canEdit = ["admin", "company_owner", "owner_cleaner", "business_owner", "manager", "district_manager"].includes(user?.role);

  return (
    <Screen>
      <Header title="Country & region" subtitle="Address, phone, dates, time and currency" onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
        <Card style={{ gap: spacing.md }}>
          <CountryPicker value={country} onChange={canEdit ? changeCountry : () => {}} />
          <Text style={{ color: colors.muted }}>Time zone</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {zones.map((z) => (
              <Pressable key={z} disabled={!canEdit} onPress={() => setTz(z)} style={{ paddingHorizontal: 10, paddingVertical: 6, borderRadius: 8, backgroundColor: tz === z ? colors.brand : colors.surfaceSecondary }}>
                <Text style={{ color: tz === z ? "#fff" : colors.onSurface, fontSize: 12 }}>{z.replace("_", " ")}</Text>
              </Pressable>
            ))}
          </View>
          {canEdit ? <Button title="Save" onPress={save} testID="locale-save" /> : <Text style={{ color: colors.muted }}>Only company admins can change these settings.</Text>}
          {msg ? <Text style={{ color: colors.onSurface }}>{msg}</Text> : null}
        </Card>
        {loc ? (
          <Card style={{ gap: 6 }} testID="locale-summary">
            <Text style={{ color: colors.onSurface, fontWeight: "700" }}>Current settings</Text>
            <Text style={{ color: colors.muted }}>Country: {COUNTRY_NAMES[loc.country]}</Text>
            <Text style={{ color: colors.muted }}>Time zone: {loc.timezone}</Text>
            <Text style={{ color: colors.muted }}>{loc.region_label} · {loc.postal_label} (e.g. {loc.postal_example})</Text>
            <Text style={{ color: colors.muted }}>Phone code: +{loc.dial_code}</Text>
            <Text style={{ color: colors.muted }}>Date: {formatDate("2027-01-31", loc)} · Time: {formatTime("14:30", loc)}</Text>
            <Text style={{ color: colors.muted }}>Currency: {money(29.99, loc)} · Tax: {loc.tax_label}</Text>
          </Card>
        ) : null}
      </ScrollView>
    </Screen>
  );
}
