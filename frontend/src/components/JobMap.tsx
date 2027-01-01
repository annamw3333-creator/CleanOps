import React from "react";
import { Platform } from "react-native";
import JobMapFallback from "./JobMapFallback";

// Native maps; Expo Go / web fall back.
let MapImpl: any = JobMapFallback;
try {
  if (Platform.OS !== "web") {
    // eslint-disable-next-line @typescript-eslint/no-var-requires
    const Maps = require("react-native-maps");
    MapImpl = function JobMapNative({ jobs, region, onSelect }: any) {
      const MapView = Maps.default;
      const Marker = Maps.Marker;
      return (
        <MapView style={{ flex: 1 }} initialRegion={region}>
          {(jobs || []).map((j: any) => (
            <Marker key={j.job_id} coordinate={{ latitude: j.latitude, longitude: j.longitude }} onPress={() => onSelect?.(j)} />
          ))}
        </MapView>
      );
    };
  }
} catch {
  MapImpl = JobMapFallback;
}
export default MapImpl;
