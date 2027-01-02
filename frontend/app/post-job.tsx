import React, { useState } from "react";
import { View, Text, ScrollView } from "react-native";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { RegionPicker } from "@/src/components/CountryPicker";
import { localeOf, formatDate, parseDate, validPostal, toE164, formatPhoneLocal } from "@/src/locale";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";

export default function PostJobScreen() {
  const router = useRouter();
  return (
    <Screen>
      <Header title="Create a job" subtitle="Add a clean for your team" onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}>
        <Card>
          <PostJobForm onDone={(id) => router.replace(`/job/${id}`)} />
        </Card>
      </ScrollView>
    </Screen>
  );
}

function PostJobForm({ onDone }: { onDone: (id: string) => void }) {
  const { user } = useAuth() as any;
  const locale = localeOf(user);
  const [title, setTitle] = useState("Standard clean");
  const [address, setAddress] = useState("");
  const [city, setCity] = useState("");
  const [region, setRegion] = useState("");
  const [postal, setPostal] = useState("");
  const [phone, setPhone] = useState("");
  const [clientName, setClientName] = useState("");
  const [payRate, setPayRate] = useState("30");
  const [date, setDate] = useState(formatDate(new Date().toISOString().slice(0, 10), locale));
  const [err, setErr] = useState("");
  return (
    <View style={{ gap: spacing.md }}>
      <Input label="Title" value={title} onChangeText={setTitle} />
      <Input label="Client name" value={clientName} onChangeText={setClientName} />
      <Input label="Street address" value={address} onChangeText={setAddress} />
      <Input label="City" value={city} onChangeText={setCity} />
      <RegionPicker country={locale.country} value={region} onChange={setRegion} />
      <Input label={locale.postal_label} value={postal} onChangeText={setPostal} placeholder={locale.postal_example} autoCapitalize="characters" />
      <Input
        label={"Client phone (+" + locale.dial_code + ")"}
        value={phone}
        onChangeText={(v: string) => setPhone(formatPhoneLocal(v, locale.country))}
        keyboardType="phone-pad"
      />
      {phone ? <Text style={{ color: colors.muted, fontSize: 12 }}>Saved as {toE164(phone, locale.country)}</Text> : null}
      <Input label={"Date (" + locale.date_format + ")"} value={date} onChangeText={setDate} placeholder={locale.date_format} />
      <Input label={"Pay rate per hour (" + locale.currency + ")"} value={payRate} onChangeText={setPayRate} keyboardType="decimal-pad" />
      {err ? <Text style={{ color: colors.error }}>{err}</Text> : null}
      <Button title="Create job" onPress={async () => {
        setErr("");
        const iso = parseDate(date, locale);
        if (!iso) { setErr("Enter the date as " + locale.date_format); return; }
        if (!validPostal(postal, locale.country)) { setErr("Enter a valid " + locale.postal_label + " (e.g. " + locale.postal_example + ")"); return; }
        try {
          const check = await api.post("/locale/validate", { region, postal_code: postal, phone });
          if (check && check.ok === false) { setErr(Object.values(check.errors || {}).join(" ")); return; }
        } catch { /* offline validation below still applies */ }
        const fullAddress = [address, city, region, postal ? postal.toUpperCase() : ""].filter(Boolean).join(", ");
        const j = await api.post("/jobs", {
          title, address: fullAddress, latitude: 0, longitude: 0, date: iso, clean_type: "standard",
          start_window_from: "09:00", start_window_to: "11:00",
          estimated_duration: 2, pay_rate: Number(payRate) || 0, client_name: clientName,
          client_phone: phone ? toE164(phone, locale.country) : "",
          client_notes: "", manager_notes: "", required_qualifications: [],
        });
        onDone(j.job_id);
      }} />
    </View>
  );
}
