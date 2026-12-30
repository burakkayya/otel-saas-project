import { Directory, File, Paths } from "expo-file-system";

/** Son görülen ekran verisi: internet yokken de son öneriler okunur. Çıkışta tamamı silinir. */
type Saved<T> = { at: number; data: T };
const folder = () => new Directory(Paths.cache, "ekranlar");
const fileFor = (key: string) => new File(folder(), `${key.replace(/[^a-z0-9]+/gi, "_")}.json`);

export function save(key: string, data: unknown): void {
  try {
    folder().create({ intermediates: true, idempotent: true });
    const file = fileFor(key);
    if (!file.exists) file.create();
    file.write(JSON.stringify({ at: Date.now(), data }));
  } catch {
    // disk dolu olabilir: ekran yine çalışır, yalnız çevrimdışı kopya olmaz
  }
}

export function load<T>(key: string): Saved<T> | null {
  try {
    const file = fileFor(key);
    return file.exists ? (JSON.parse(file.textSync()) as Saved<T>) : null;
  } catch {
    return null;
  }
}

export function clear(): void {
  for (const dir of [folder(), new Directory(Paths.cache, "raporlar")]) {
    try {
      if (dir.exists) dir.delete();
    } catch {
      // silinemeyen önbelleği sistem temizler
    }
  }
}

/** Uygulama bu telefonda ilk kez mi açılıyor? */
export function firstRun(): boolean {
  try {
    const mark = new File(Paths.document, "kuruldu");
    if (mark.exists) return false;
    mark.create();
    return true;
  } catch {
    return false;
  }
}
