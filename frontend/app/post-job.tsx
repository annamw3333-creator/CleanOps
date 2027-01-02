
import React, { useEffect, useState } from "react";
import { View, Text, ScrollView } from "react-native";
import { useRouter, useLocalSearchParams } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { RegionPicker } from "@/src/components/CountryPicker";
import { localeOf, formatDate, parseDate, validPostal, toE164, formatPhoneLocal } from "@/src/locale";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";

export default function CleanOpsScreen() {
  const router = useRouter();
  const { user, logout } = useAuth();
  const params = useLocalSearchParams();
  const [data, setData] = useState<any>(null);
  const [msg, setMsg] = useState("");
  const screen = "post-job";

  useEffect(() => {
    (async () => {
      try {
        if (screen === "profile") setData(user);
        else if (screen === "jobs") setData(await api.get("/jobs?scope=mine"));
        else if (screen === "audit-log") setData(await api.get("/trust/audit"));
        else if (screen === "subscription") setData(await api.get("/billing/founding-status"));
        else if (screen === "clients") setData(await api.get("/clients"));
        else if (screen === "teams") setData(await api.get("/teams/mine"));
        else if (screen === "operations") setData(await api.get("/metrics"));
        else if (screen === "reconcile") setData(await api.get("/reconcile"));
        else if (screen === "sms-settings") setData(await api.get("/twilio/status"));
        else if (screen === "checklist-templates") setData(await api.get("/checklist-templates"));
        else if (screen === "job" && params.id) setData(await api.get(`/jobs/${params.id}`));
        else if (screen === "employee" && params.id) setData(await api.get(`/users/${params.id}`));
        else if (screen === "onboarding") setData(await api.get("/onboarding"));
        else if (screen === "live-map") setData(await api.get("/fleet/live"));
        else if (screen === "driver") setData(await api.get("/driver/earnings"));
        else if (screen === "booking-form") setData({ owner_id: user?.user_id });
        else if (screen === "availability") setData({ availability: user?.availability });
        else if (screen === "chat" || screen === "chat-detail") setData(await api.get("/conversations"));
        else if (screen === "map") setData(await api.get("/jobs?scope=available"));
        else if (screen === "feedback") setData({ token: params.token });
        else if (screen === "appearance") setData({ company_color: user?.company_color });
      } catch (e: any) { setMsg(e.message); }
    })();
  }, [user, params.id, params.token]);

  return (
    <Screen>
      <Header title={screen} onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
        {msg ? <Text style={{ color: colors.error }}>{msg}</Text> : null}
        <Card>
          <Text style={{ color: colors.onSurface, fontWeight: "700" }}>CleanOps · {screen}</Text>
          <Text style={{ color: colors.muted, marginTop: 8 }}>{typeof data === "string" ? data : JSON.stringify(data, null, 2)?.slice(0, 2500)}</Text>
        </Card>
        {screen === "profile" ? <Button title="Sign out" variant="outline" onPress={async () => { await logout(); router.replace("/auth"); }} /> : null}
        {screen === "subscription" ? (
          <Button title="Open Stripe customer portal" onPress={async () => {
            try { const r = await api.post("/billing/portal", {}); setMsg(r.url || "ok"); }
            catch (e: any) { setMsg(e.message); }
          }} />
        ) : null}
        {screen === "job" && params.id ? (
          <>
            <Button title="Load quality pack" onPress={() => api.get(`/jobs/${params.id}/quality`).then(setData)} />
            <Button title="SMS thread" variant="outline" onPress={() => api.get(`/jobs/${params.id}/sms`).then(setData)} />
            <Button title="Issue portal link" variant="outline" onPress={() => api.post(`/portal/jobs/${params.id}/token`).then(setData)} />
          </>
        ) : null}
        {screen === "post-job" ? <PostJobForm onDone={(id) => router.replace(`/job/${id}`)} /> : null}
        {screen === "operations" ? (
          <Button title="Day PDF" onPress={async () => {
            const d = new Date().toISOString().slice(0, 10);
            setMsg(`GET /api/reports/day.pdf?date=${d}`);
          }} />
        ) : null}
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
