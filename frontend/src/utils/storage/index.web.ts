import AsyncStorage from "@react-native-async-storage/async-storage";
import { AssertNoExtras, StorageBase, StorageItemValue } from "./storage-base";
export class Storage extends StorageBase {
  async getItem<Fallback extends StorageItemValue>(key: string, fallback: Fallback) {
    try { return this.retrieve(await AsyncStorage.getItem(key), fallback); } catch (e) { this.warn("getItem", key, e); return fallback; }
  }
  async setItem<Value extends StorageItemValue>(key: string, value: Value) {
    try { await AsyncStorage.setItem(key, JSON.stringify(value)); return true; } catch (e) { this.warn("setItem", key, e); return false; }
  }
  async removeItem(key: string) {
    try { await AsyncStorage.removeItem(key); return true; } catch (e) { this.warn("removeItem", key, e); return false; }
  }
  async secureGet<Fallback extends StorageItemValue>(key: string, fallback: Fallback) { return this.getItem(key, fallback); }
  async secureSet<Value extends StorageItemValue>(key: string, value: Value) { return this.setItem(key, value); }
  async secureRemove(key: string) { return this.removeItem(key); }
}
export const storage = new Storage();
type _NoExtras = AssertNoExtras<Exclude<keyof Storage, keyof StorageBase>>;
