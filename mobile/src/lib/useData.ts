import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";

import { ApiError, request } from "./api";
import * as cache from "./cache";

const FRESH = 60_000; // bir dakikadan yeni veri ekrana dönüşte yeniden istenmez
const LATE = 1_500; // yeni veri bu kadar gecikirse görünen kopyanın zamanı yazılır

let version = 0;
const watching = new Set<() => Promise<void>>();

/** Bir işlem öneriyi, rakibi ya da ayarı değiştirdi: görünen ekran hemen, ötekiler bir sonraki bakışta yenilenir. */
export async function markChanged(): Promise<void> {
  version += 1;
  await Promise.all([...watching].map((load) => load()));
}

export type Data<T> = {
  data: T | null;
  at: number; // verinin alındığı an
  error: ApiError | null;
  loading: boolean; // hiç veri yokken ilk yükleme
  switching: boolean; // başka dönem seçildi, önceki dönemin verisi görünüyor
  late: boolean; // telefondaki eski kopya görünüyor, yenisi gecikti
  refreshing: boolean; // elle yenileme
  refresh: () => Promise<void>; // elle: göstergesiyle
  reload: () => Promise<void>; // kendiliğinden: sessiz
};

export function useData<T>(path: string): Data<T> {
  const [shown, setShown] = useState<{ path: string; at: number; data: T } | null>(null);
  const [failed, setFailed] = useState<{ path: string; error: ApiError } | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const last = useRef({ path: "", at: 0, version: -1 });
  const wanted = useRef(path);
  wanted.current = path;

  const reload = useCallback(async () => {
    const asked = version;
    const timer = setTimeout(() => setWaiting(true), LATE);
    try {
      const data = await request<T>(path);
      cache.save(path, data);
      if (wanted.current !== path) return; // bu arada başka dönem ya da oda seçildi
      last.current = { path, at: Date.now(), version: asked };
      setShown({ path, at: Date.now(), data });
      setFailed(null);
    } catch (e) {
      if (wanted.current === path && e instanceof ApiError && e.kind !== "ended") setFailed({ path, error: e });
    } finally {
      clearTimeout(timer);
      setWaiting(false);
    }
  }, [path]);

  const check = useCallback(() => {
    const l = last.current;
    if (l.path !== path || l.version !== version || Date.now() - l.at > FRESH) void reload();
  }, [reload, path]);

  useFocusEffect(useCallback(() => {
    setShown((now) => {
      if (now?.path === path) return now;
      const saved = cache.load<T>(path);
      return saved ? { path, ...saved } : now; // seçim değişirken ekran boşalmaz; yeni veri gelince yer değiştirir
    });
    check();
    watching.add(reload);
    return () => { watching.delete(reload); };
  }, [check, path, reload]));

  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") check(); });
    return () => sub.remove();
  }, [check]);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    await reload();
    setRefreshing(false);
  }, [reload]);

  // Seçilen dönem yüklenemediyse önceki dönemin verisi onun yerine gösterilmez
  const error = failed?.path === path ? failed.error : null;
  const usable = shown && (shown.path === path || !error) ? shown : null;
  const at = usable?.at ?? 0;
  return {
    data: usable?.data ?? null, at, error, loading: !usable && !error, switching: !!usable && usable.path !== path,
    late: !!usable && usable.path === path && waiting && Date.now() - at > FRESH, refreshing, refresh, reload,
  };
}
