import Constants, { ExecutionEnvironment } from "expo-constants";
import { useFonts } from "expo-font";
const ICON_VECTOR_VERSION = "15.0.3";
const ICON_FAMILIES: Record<string, string> = {
  ionicons: "Ionicons", feather: "Feather", material: "MaterialIcons",
};
const cdnUrl = (file: string) =>
  `https://cdn.jsdelivr.net/npm/@expo/vector-icons@${ICON_VECTOR_VERSION}/build/vendor/react-native-vector-icons/Fonts/${file}.ttf`;
export const useIconFonts = (): readonly [boolean, Error | null] =>
  useFonts(Constants.executionEnvironment === ExecutionEnvironment.StoreClient
    ? Object.fromEntries(Object.entries(ICON_FAMILIES).map(([k, f]) => [k, cdnUrl(f)]))
    : {});
