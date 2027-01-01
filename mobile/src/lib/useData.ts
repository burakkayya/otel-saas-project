import { useFocusEffect, useNavigation } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";

import { ApiError, request, sessionNow } from "./api";
import * as cache from "./cache";

const FRESH = 60_000; // bir dakikadan yeni veri ekrana dönüşte yeniden istenmez
const LATE = 1_500; // yeni veri bu kadar gecikirse görünen kopyanın zamanı yazılır

let version = 0;
const mounted = new Set<() => Promise<void> | undefined>(); // kurulu ekranlar; yalnız görünen yeniden ister

/** Bir işlem öneriyi, rakibi ya da ayarı değiştirdi: görünen ekran hemen, ötekiler bir sonraki bakışta yenilenir. */
export async function markChanged(): Promise<void> {
  version += 1;
  await Promise.all([...mounted].map((load) => load()));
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
  const turn = useRef(0);
  const asking = useRef(""); // yanıtı beklenen adres: aynı adres ikinci kez istenmez

  const reload = useCallback(async () => {
    const asked = version, session = sessionNow(), mine = ++turn.current;
    // Bu arada daha yeni bir istek, başka bir seçim ya da çıkış olduysa geç gelen yanıt hiçbir şeyi değiştirmez
    const latest = () => mine === turn.current && wanted.current === path && session === sessionNow();
    const timer = setTimeout(() => { if (latest()) setWaiting(true); }, LATE);
    asking.current = path;
    try {
      const data = await request<T>(path);
      if (!latest()) return;
      cache.save(path, data);
      last.current = { path, at: Date.now(), version: asked };
      setShown({ path, at: Date.now(), data });
      setFailed(null);
    } catch (e) {
      if (latest() && e instanceof ApiError && e.kind !== "ended") setFailed({ path, error: e });
    } finally {
      clearTimeout(timer);
      if (mine === turn.current) { setWaiting(false); asking.current = ""; }
    }
  }, [path]);

  const check = useCallback(() => {
    const l = last.current;
    if (asking.current !== path && (l.path !== path || l.version !== version || Date.now() - l.at > FRESH)) void reload();
  }, [reload, path]);

  const open = useCallback(() => {
    setShown((now) => {
      if (now?.path === path) return now;
      const saved = cache.load<T>(path);
      return saved ? { path, ...saved } : now; // seçim değişirken ekran boşalmaz; yeni veri gelince yer değiştirir
    });
    check();
  }, [check, path]);

  // Giriş sonrası ilk açılan ekrana "odaklandı" bildirimi gelmeyebiliyor: kısa süre sonra ekrandaysa veri yine istenir.
  // Görünmeyen sekmeler de kurulur; onlar açılana kadar beklenir
  const navigation = useNavigation();
  useEffect(() => {
    const timer = setTimeout(() => { if (navigation.isFocused()) open(); }, 300);
    return () => clearTimeout(timer);
  }, [open, navigation]);
  useFocusEffect(useCallback(() => { open(); }, [open]));

  // İşlemden sonra yenileme odak bildirimine bağlı değildir: o an ekranda olup olmadığı sorulur
  useEffect(() => {
    const load = () => (navigation.isFocused() ? reload() : undefined);
    mounted.add(load);
    return () => { mounted.delete(load); };
  }, [reload, navigation]);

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
