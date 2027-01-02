import React, { useCallback, useState } from "react";
import { View, Text, ScrollView, RefreshControl, Pressable } from "react-native";
import { useRouter, useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "@/src/api";
import { Screen, Header, Card, Button, Input, colors, spacing } from "@/src/components/UI";

const TYPES: { id: string; label: string }[] = [
  { id: "standard", label: "Standard" },
  { id: "deep", label: "Deep clean" },
  { id: "airbnb", label: "Guest turnover" },
  { id: "move_out", label: "Move-out" },
];

export default function ChecklistTemplatesScreen() {
  const router = useRouter();
  const [data, setData] = useState<Record<string, any>>({});
  const [type, setType] = useState("standard");
  const [tasks, setTasks] = useState<string[]>([]);
  const [photos, setPhotos] = useState<string[]>([]);
  const [mandatory, setMandatory] = useState(true);
  const [newTask, setNewTask] = useState("");
  const [newPhoto, setNewPhoto] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const apply = (all: Record<string, any>, t: string) => {
    const tpl = all[t] || {};
    setTasks([...(tpl.tasks || [])]);
    setPhotos([...(tpl.photos || [])]);
    setMandatory(tpl.mandatory !== false);
  };

  const load = useCallback(async () => {
    try {
      setError("");
      const all = await api.get("/checklist-templates");
      setData(all || {});
      apply(all || {}, type);
    } catch (e: any) {
      setError(e?.message || "Couldn't load checklist templates");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [type]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const choose = (t: string) => { setType(t); setMsg(""); apply(data, t); };

  const save = async () => {
    setSaving(true); setMsg(""); setError("");
    try {
      await api.put("/checklist-templates", { clean_type: type, tasks, photos, mandatory });
      setMsg("Template saved. New jobs of this type will use it.");
      const all = await api.get("/checklist-templates");
      setData(all || {});
    } catch (e: any) {
      setError(e?.message || "Couldn't save the template");
    } finally {
      setSaving(false);
    }
  };

  const reset = async () => {
    setSaving(true); setMsg(""); setError("");
    try {
      await api.del(`/checklist-templates/${type}`);
      setMsg("Reset to the default checklist.");
      const all = await api.get("/checklist-templates");
      setData(all || {});
      apply(all || {}, type);
    } catch (e: any) {
      setError(e?.message || "Couldn't reset the template");
    } finally {
      setSaving(false);
    }
  };

  const List = ({ items, setItems, icon }: { items: string[]; setItems: (v: string[]) => void; icon: any }) => (
    <View>
      {items.map((t, i) => (
        <View key={i} style={{ flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 9, borderBottomWidth: 1, borderBottomColor: colors.divider }}>
          <Ionicons name={icon} size={20} color={colors.gold} />
          <Text style={{ flex: 1, color: colors.onSurface }}>{t}</Text>
          <Pressable onPress={() => setItems(items.filter((_, j) => j !== i))} hitSlop={8} accessibilityLabel={"Remove " + t}>
            <Ionicons name="trash-outline" size={18} color={colors.muted} />
          </Pressable>
        </View>
      ))}
      {!items.length ? <Text style={{ color: colors.muted, paddingVertical: 8 }}>None yet.</Text> : null}
    </View>
  );

  return (
    <Screen>
      <Header title="Checklist Templates" subtitle="Tasks and photo proof for each clean type" onBack={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)"))} />
      <ScrollView
        contentContainerStyle={{ padding: spacing.lg, gap: spacing.md, paddingBottom: 60 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} tintColor={colors.gold} />}
      >
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
          {TYPES.map((t) => (
            <Pressable key={t.id} onPress={() => choose(t.id)} style={{ paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, backgroundColor: type === t.id ? colors.gold : colors.surfaceSecondary, borderWidth: 1, borderColor: type === t.id ? colors.gold : colors.border }}>
              <Text style={{ color: type === t.id ? colors.onGold : colors.onSurface, fontWeight: "700", fontSize: 13 }}>{t.label}</Text>
            </Pressable>
          ))}
        </View>
        {error ? <Text style={{ color: colors.error }}>{error}</Text> : null}
        {msg ? <Text style={{ color: colors.sage }}>{msg}</Text> : null}

        <Card>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 4 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 16 }}>Tasks</Text>
            <Text style={{ color: colors.muted, fontSize: 12 }}>{data[type]?.custom ? "Custom template" : "Default template"}</Text>
          </View>
          <List items={tasks} setItems={setTasks} icon="checkbox-outline" />
          <View style={{ flexDirection: "row", gap: 8, alignItems: "flex-end", marginTop: 10 }}>
            <View style={{ flex: 1 }}><Input label="Add a task" value={newTask} onChangeText={setNewTask} placeholder="e.g. Wipe light switches" /></View>
            <Button title="Add" variant="outline" onPress={() => { if (newTask.trim()) { setTasks([...tasks, newTask.trim()]); setNewTask(""); } }} />
          </View>
        </Card>

        <Card>
          <Text style={{ color: colors.onSurface, fontWeight: "800", fontSize: 16, marginBottom: 4 }}>Required photo proof</Text>
          <List items={photos} setItems={setPhotos} icon="camera-outline" />
          <View style={{ flexDirection: "row", gap: 8, alignItems: "flex-end", marginTop: 10 }}>
            <View style={{ flex: 1 }}><Input label="Add a photo requirement" value={newPhoto} onChangeText={setNewPhoto} placeholder="e.g. Finished kitchen" /></View>
            <Button title="Add" variant="outline" onPress={() => { if (newPhoto.trim()) { setPhotos([...photos, newPhoto.trim()]); setNewPhoto(""); } }} />
          </View>
        </Card>

        <Card onPress={() => setMandatory(!mandatory)} style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <Ionicons name={mandatory ? "checkbox" : "square-outline"} size={24} color={mandatory ? colors.gold : colors.muted} />
          <View style={{ flex: 1 }}>
            <Text style={{ color: colors.onSurface, fontWeight: "700" }}>Checklist is mandatory</Text>
            <Text style={{ color: colors.muted, fontSize: 12 }}>Cleaners must finish every item before completing the job.</Text>
          </View>
        </Card>

        <Button title="Save template" variant="secondary" loading={saving} onPress={save} />
        {data[type]?.custom ? <Button title="Reset to default" variant="outline" onPress={reset} /> : null}
      </ScrollView>
    </Screen>
  );
}
