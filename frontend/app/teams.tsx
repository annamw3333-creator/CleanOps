import React, { useEffect, useState } from "react";
import { View, Text, ScrollView, Pressable } from "react-native";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";
import { useTheme } from "@/src/ThemeContext";

const ROLES = [
  { id: "cleaner", label: "Cleaner" },
  { id: "manager", label: "Manager" },
  { id: "district_manager", label: "District manager" },
  { id: "business_owner", label: "Business owner" },
];

export default function TeamsScreen() {
  const router = useRouter();
  const { user } = useAuth() as any;
  const { buttonColor, fontFamily } = useTheme();
  const [teams, setTeams] = useState<any[]>([]);
  const [regions, setRegions] = useState<any[]>([]);
  const [msg, setMsg] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("cleaner");
  const [region, setRegion] = useState("");
  const [district, setDistrict] = useState("");
  const [city, setCity] = useState("");

  const districts = regions.find((r) => r.name === region)?.districts || [];

  const load = async () => {
    try {
      const [t, g] = await Promise.all([api.get("/teams/mine"), api.get("/geo/regions")]);
      setTeams(Array.isArray(t) ? t : t?.teams || []);
      setRegions(g?.regions || []);
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const addMember = async () => {
    try {
      setMsg("");
      await api.post("/teams/create-cleaner", {
        name, email, role, region, district, city,
      });
      setMsg("Invite sent — member must set password via email link.");
      setName(""); setEmail(""); setCity("");
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const isMgmt = ["business_owner", "company_owner", "owner_cleaner", "manager", "district_manager", "admin"].includes(user?.role);

  return (
    <Screen>
      <Header title="Team" onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
        {msg ? <Text style={{ color: colors.error, fontFamily }}>{msg}</Text> : null}

        <Card>
          <Text style={{ color: colors.onSurface, fontWeight: "700", fontFamily }}>Your teams</Text>
          {teams.length === 0 ? (
            <Text style={{ color: colors.muted, marginTop: 8, fontFamily }}>No teams yet.</Text>
          ) : (
            teams.map((t) => (
              <Pressable key={t.team_id || t.name} onPress={() => {}} style={{ marginTop: 10 }}>
                <Text style={{ color: colors.onSurface, fontFamily }}>{t.name}</Text>
                <Text style={{ color: colors.muted, fontSize: 12, fontFamily }}>
                  {(t.members_info || t.members || []).length} members
                </Text>
              </Pressable>
            ))
          )}
        </Card>

        {isMgmt ? (
          <Card>
            <Text style={{ color: colors.onSurface, fontWeight: "700", marginBottom: 8, fontFamily }}>Add team member</Text>
            <Input label="Name" value={name} onChangeText={setName} />
            <Input label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" />
            <Text style={{ color: colors.muted, marginTop: 8, fontFamily }}>Role</Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginVertical: 6 }}>
              {ROLES.map((r) => (
                <Pressable key={r.id} onPress={() => setRole(r.id)}
                  style={{ paddingHorizontal: 10, paddingVertical: 6, borderRadius: 8, backgroundColor: role === r.id ? buttonColor : colors.surfaceSecondary }}>
                  <Text style={{ color: role === r.id ? "#fff" : colors.onSurface, fontFamily }}>{r.label}</Text>
                </Pressable>
              ))}
            </View>
            <Text style={{ color: colors.muted, fontFamily }}>Region</Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginVertical: 6 }}>
              {regions.map((r) => (
                <Pressable key={r.id || r.name} onPress={() => { setRegion(r.name); setDistrict(""); }}
                  style={{ paddingHorizontal: 10, paddingVertical: 6, borderRadius: 8, backgroundColor: region === r.name ? buttonColor : colors.surfaceSecondary }}>
                  <Text style={{ color: region === r.name ? "#fff" : colors.onSurface, fontSize: 12, fontFamily }}>{r.name}</Text>
                </Pressable>
              ))}
            </View>
            <Text style={{ color: colors.muted, fontFamily }}>District</Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginVertical: 6 }}>
              {districts.map((d: any) => (
                <Pressable key={d.id || d.name} onPress={() => setDistrict(d.name)}
                  style={{ paddingHorizontal: 10, paddingVertical: 6, borderRadius: 8, backgroundColor: district === d.name ? buttonColor : colors.surfaceSecondary }}>
                  <Text style={{ color: district === d.name ? "#fff" : colors.onSurface, fontSize: 12, fontFamily }}>{d.name}</Text>
                </Pressable>
              ))}
            </View>
            <Input label="City" value={city} onChangeText={setCity} placeholder="e.g. Calgary" />
            <Button title="Send invite" onPress={addMember} style={{ marginTop: 12, backgroundColor: buttonColor }} />
          </Card>
        ) : null}
      </ScrollView>
    </Screen>
  );
}
