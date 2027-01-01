import React, { useEffect, useState } from "react";
import { View, Text, ScrollView } from "react-native";
import { useRouter, useLocalSearchParams } from "expo-router";
import { useAuth } from "@/src/AuthContext";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";
import { useTheme } from "@/src/ThemeContext";

export default function EmployeeScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const { user } = useAuth() as any;
  const { buttonColor, fontFamily } = useTheme();
  const [profile, setProfile] = useState<any>(null);
  const [docs, setDocs] = useState<any[]>([]);
  const [photos, setPhotos] = useState<any>(null);
  const [docTitle, setDocTitle] = useState("");
  const [msg, setMsg] = useState("");

  const isMgmt = ["business_owner", "company_owner", "owner_cleaner", "manager", "district_manager", "admin"].includes(user?.role);

  const load = async () => {
    try {
      setProfile(await api.get(`/users/${id}`));
      setDocs((await api.get(`/team/${id}/documents`)).documents || []);
      setPhotos(await api.get(`/team/${id}/clean-photos`));
    } catch (e: any) { setMsg(e.message); }
  };

  useEffect(() => { if (id) load(); }, [id]);

  return (
    <Screen>
      <Header title={profile?.name || "Team member"} onBack={() => router.back()} />
      <ScrollView contentContainerStyle={{ padding: spacing.lg, gap: spacing.md }}>
        {msg ? <Text style={{ color: colors.error, fontFamily }}>{msg}</Text> : null}
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>{profile?.name}</Text>
          <Text style={{ color: colors.muted, fontFamily }}>{profile?.role} · {profile?.email}</Text>
          <Text style={{ color: colors.muted, fontFamily }}>
            {[profile?.region, profile?.district, profile?.city].filter(Boolean).join(" → ") || "No geo set"}
          </Text>
          {isMgmt && profile?.role === "cleaner" ? (
            <Button title="Promote to manager" style={{ marginTop: 12, backgroundColor: buttonColor }}
              onPress={async () => {
                try {
                  await api.post(`/team/${id}/promote`, { to_role: "manager" });
                  setMsg("Promoted"); load();
                } catch (e: any) { setMsg(e.message); }
              }} />
          ) : null}
        </Card>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>Private documents</Text>
          {(docs || []).map((d) => (
            <Text key={d.doc_id} style={{ color: colors.onSurface, marginTop: 6, fontFamily }}>{d.title} · {d.doc_type}</Text>
          ))}
          {(isMgmt || user?.user_id === id) ? (
            <>
              <Input label="New doc title" value={docTitle} onChangeText={setDocTitle} />
              <Button title="Upload placeholder doc" style={{ marginTop: 8, backgroundColor: buttonColor }}
                onPress={async () => {
                  try {
                    await api.post(`/team/${id}/documents`, { title: docTitle || "Hire doc", doc_type: "hire" });
                    setDocTitle(""); load();
                  } catch (e: any) { setMsg(e.message); }
                }} />
            </>
          ) : null}
        </Card>
        <Card>
          <Text style={{ fontWeight: "700", color: colors.onSurface, fontFamily }}>Clean Score photos</Text>
          <Text style={{ color: colors.muted, fontFamily }}>
            Folders: {(photos?.folders || []).length} · Files: {(photos?.files || []).length}
          </Text>
          {(photos?.folders || []).slice(0, 20).map((f: any) => (
            <Text key={f.doc_id || f.folder_name} style={{ color: colors.onSurface, marginTop: 4, fontFamily }}>
              {f.folder_name} / {f.group_name} ({f.photo_count || 0})
            </Text>
          ))}
        </Card>
      </ScrollView>
    </Screen>
  );
}
