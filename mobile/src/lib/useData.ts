import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";

import { ApiError, request } from "./api";
import * as cache from "./cache";

const FRESH = 60_000; // bir dakikadan yeni veri ekrana dönüşte yeniden istenmez

/** Bir işlem öneriyi, rakibi ya da ayarı değiştirdi: bütün ekranlar bir sonraki bakışta yenilenir. */
let version = 0;
export const markChanged = () => { version += 1; };

export type Data<T> = {
  data: T | null;
  at: number; // verinin alındığı an
  error: ApiError | null;
  loading: boolean; // hiç veri yokken ilk yükleme
  switching: boolean; // başka dönem seçildi, önceki dönemin verisi görünüyor
  refreshing: boolean; // elle yenileme
  refresh: () => Promise<void>;
};

export function useData<T>(path: string): Data<T> {
  const [shown, setShown] = useState<{ path: string; at: number; data: T } | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const last = useRef({ path: "", at: 0, version: -1 });
  const wanted = useRef(path);
  wanted.current = path;

  const fetchNow = useCallback(async () => {
    const asked = version;
    try {
      const data = await request<T>(path);
      cache.save(path, data);
      if (wanted.current !== path) return; // bu arada başka dönem ya da oda seçildi
      last.current = { path, at: Date.now(), version: asked };
      setShown({ path, at: Date.now(), data });
      setError(null);
    } catch (e) {
      if (wanted.current === path && e instanceof ApiError && e.kind !== "ended") setError(e);
    }
  }, [path]);

  const check = useCallback(() => {
    const l = last.current;
    if (l.path !== path || l.version !== version || Date.now() - l.at > FRESH) void fetchNow();
  }, [fetchNow, path]);

  useFocusEffect(useCallback(() => {
    setShown((now) => {
      if (now?.path === path) return now;
      const saved = cache.load<T>(path);
      return saved ? { path, ...saved } : now; // seçim değişirken ekran boşalmaz; yeni veri gelince yer değiştirir
    });
    check();
  }, [check, path]));

  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") check(); });
    return () => sub.remove();
  }, [check]);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    await fetchNow();
    setRefreshing(false);
  }, [fetchNow]);

  // Seçilen dönem yüklenemediyse önceki dönemin verisi onun yerine gösterilmez
  const usable = shown && (shown.path === path || !error) ? shown : null;
  return { data: usable?.data ?? null, at: usable?.at ?? 0, error, loading: !usable && !error, switching: !!usable && usable.path !== path, refreshing, refresh };
}
