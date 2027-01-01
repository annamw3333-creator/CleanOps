/**
 * Cleaner offline sync queue helper.
 * Queues mutations while offline and flushes to POST /api/sync/queue.
 */
import { storage } from "@/src/utils/storage";
import { api } from "@/src/api";

const KEY = "cleanops_offline_queue";

export type OfflineItem = {
  client_id: string;
  method: string;
  path: string;
  body?: Record<string, unknown>;
  created_at: string;
};

async function load(): Promise<OfflineItem[]> {
  const raw = await storage.getItem<string>(KEY, "[]");
  try { return JSON.parse(raw || "[]"); } catch { return []; }
}

async function save(items: OfflineItem[]) {
  await storage.setItem(KEY, JSON.stringify(items));
}

export async function enqueue(path: string, body?: Record<string, unknown>, method = "POST") {
  const items = await load();
  items.push({
    client_id: `c_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    method,
    path,
    body,
    created_at: new Date().toISOString(),
  });
  await save(items);
  return items.length;
}

export async function flushQueue() {
  const items = await load();
  if (!items.length) return { flushed: 0 };
  const res = await api.post("/sync/queue", { items });
  const applied = new Set((res.results || []).filter((r: any) => r.status === "applied" || r.status === "duplicate").map((r: any) => r.client_id));
  const remaining = items.filter((i) => !applied.has(i.client_id));
  await save(remaining);
  return { flushed: items.length - remaining.length, remaining: remaining.length, results: res.results };
}

export async function pendingCount() {
  return (await load()).length;
}
