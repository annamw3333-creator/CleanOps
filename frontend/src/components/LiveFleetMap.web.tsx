import React, { useEffect, useRef, useState } from "react";
import { View, Text, ActivityIndicator } from "react-native";
import { colors } from "@/src/theme";

export type MapMarker = {
  id: string;
  latitude: number;
  longitude: number;
  kind: "job" | "crew";
  color: string;
  label: string;
  sublabel?: string;
  badge?: string;
  onPress?: () => void;
};


declare global {
  interface Window { L?: any }
}

const LEAFLET_JS = "/vendor/leaflet/leaflet.js";
const LEAFLET_CSS = "/vendor/leaflet/leaflet.css";

let leafletPromise: Promise<any> | null = null;

function loadLeaflet(): Promise<any> {
  if (typeof window === "undefined" || typeof document === "undefined") return Promise.reject(new Error("no window"));
  if (window.L) return Promise.resolve(window.L);
  if (leafletPromise) return leafletPromise;
  leafletPromise = new Promise((resolve, reject) => {
    if (!document.querySelector('link[data-cleanops-leaflet]')) {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = LEAFLET_CSS;
      link.setAttribute("data-cleanops-leaflet", "1");
      document.head.appendChild(link);
    }
    const existing = document.querySelector('script[data-cleanops-leaflet]') as HTMLScriptElement | null;
    const script = existing || document.createElement("script");
    const done = () => (window.L ? resolve(window.L) : reject(new Error("Leaflet failed to load")));
    script.addEventListener("load", done);
    script.addEventListener("error", () => { leafletPromise = null; reject(new Error("Leaflet failed to load")); });
    if (!existing) {
      script.src = LEAFLET_JS;
      script.async = true;
      script.setAttribute("data-cleanops-leaflet", "1");
      document.body.appendChild(script);
    } else if (window.L) {
      resolve(window.L);
    }
  });
  return leafletPromise;
}

function esc(s: any) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c] as string));
}

function markerHtml(m: MapMarker) {
  const shape = m.kind === "crew"
    ? `<div style="width:32px;height:32px;border-radius:16px;background:${m.color};border:3px solid #fff;box-shadow:0 2px 8px rgba(0,0,0,.45);display:flex;align-items:center;justify-content:center;color:#0A192F;font-weight:800;font-size:12px;font-family:system-ui,sans-serif;flex:none">${esc(m.badge || "")}</div>`
    : `<div style="width:28px;height:28px;border-radius:14px 14px 14px 3px;transform:rotate(-45deg);background:${m.color};border:3px solid #fff;box-shadow:0 2px 8px rgba(0,0,0,.45);flex:none"></div>`;
  const label = `<div style="padding:2px 7px;border-radius:8px;background:rgba(14,20,32,.94);border:1px solid ${m.color};color:#EAECEF;font:600 11px system-ui,sans-serif;white-space:nowrap;max-width:132px;overflow:hidden;text-overflow:ellipsis;box-shadow:0 2px 6px rgba(0,0,0,.4)">${esc(m.label)}</div>`;
  if (m.kind === "crew") {
    return `<div style="display:flex;flex-direction:row;align-items:center;gap:4px;transform:translate(calc(-100% + 16px),-16px);cursor:pointer">${label}${shape}</div>`;
  }
  return `<div style="display:flex;flex-direction:row;align-items:center;gap:4px;transform:translate(-14px,-28px);cursor:pointer">${shape}${label}</div>`;
}

export default function LiveFleetMap({ markers, height = 380, fallbackCenter = [51.0447, -114.0719] as [number, number] }: { markers: MapMarker[]; height?: number; fallbackCenter?: [number, number] }) {
  const hostRef = useRef<any>(null);
  const mapRef = useRef<any>(null);
  const layerRef = useRef<any>(null);
  const fittedRef = useRef<string>("");
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    loadLeaflet()
      .then((L) => {
        if (cancelled) return;
        const el: HTMLElement | null = hostRef.current;
        if (!el) return;
        if (!mapRef.current) {
          const map = L.map(el, { zoomControl: true, attributionControl: true, scrollWheelZoom: true });
          L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
          }).addTo(map);
          map.setView(fallbackCenter, 11);
          layerRef.current = L.layerGroup().addTo(map);
          mapRef.current = map;
          setTimeout(() => map.invalidateSize(), 150);
        }
        setReady(true);
      })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => {
      cancelled = true;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const L = typeof window !== "undefined" ? window.L : null;
    const map = mapRef.current;
    const layer = layerRef.current;
    if (!ready || !L || !map || !layer) return;
    layer.clearLayers();
    const pts: [number, number][] = [];
    for (const m of markers) {
      if (!Number.isFinite(m.latitude) || !Number.isFinite(m.longitude)) continue;
      if (m.latitude === 0 && m.longitude === 0) continue;
      const icon = L.divIcon({ html: markerHtml(m), className: "cleanops-marker", iconSize: [0, 0] });
      const mk = L.marker([m.latitude, m.longitude], { icon, title: m.label, keyboard: true, zIndexOffset: m.kind === "crew" ? 500 : 0 });
      const popup = `<div style="font:13px system-ui,sans-serif;color:#0E1420"><b>${esc(m.label)}</b>${m.sublabel ? "<br/>" + esc(m.sublabel) : ""}</div>`;
      mk.bindPopup(popup);
      if (m.onPress) mk.on("click", () => m.onPress && m.onPress());
      mk.addTo(layer);
      pts.push([m.latitude, m.longitude]);
    }
    const key = pts.map((p) => p.join(",")).join("|");
    if (pts.length && key !== fittedRef.current) {
      fittedRef.current = key;
      if (pts.length === 1) map.setView(pts[0], 14);
      else map.fitBounds(L.latLngBounds(pts), { padding: [48, 48], maxZoom: 15 });
    }
    setTimeout(() => map.invalidateSize(), 100);
  }, [markers, ready]);

  return (
    <View style={{ height, borderRadius: 16, overflow: "hidden", borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary }} testID="live-fleet-map">
      <View ref={hostRef} style={{ flex: 1, width: "100%", height: "100%" }} />
      {!ready && !failed ? (
        <View style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, alignItems: "center", justifyContent: "center" }}>
          <ActivityIndicator color={colors.gold} />
        </View>
      ) : null}
      {failed ? (
        <View style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, alignItems: "center", justifyContent: "center", padding: 20 }}>
          <Text style={{ color: colors.muted, textAlign: "center" }}>The map couldn't load. Your jobs and crew are listed below.</Text>
        </View>
      ) : null}
    </View>
  );
}
