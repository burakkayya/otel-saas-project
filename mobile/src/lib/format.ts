/** Sayı ve tarih yazımı sitedekiyle aynıdır (app/web.py fmt_*). Cümleler sunucudan hazır gelir. */
const MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];
const MONTHS_LONG = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
const DAYS = ["Paz", "Pzt", "Sal", "Çar", "Per", "Cum", "Cmt"];
const DAYS_LONG = ["Pazar", "Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi"];

const grouped = (digits: string) => digits.replace(/\B(?=(\d{3})+(?!\d))/g, ".");

export function num(v: number | null | undefined, decimals = 0): string {
  if (v == null) return "—";
  const [whole, part] = Math.abs(v).toFixed(decimals).split(".");
  const negative = v < 0 && Number(`${whole}.${part ?? 0}`) !== 0;
  return `${negative ? "−" : ""}${grouped(whole!)}${part ? `,${part}` : ""}`;
}

/** Avro tutarı, işaretsiz. Ucuz odanın önerisi yarım avroyla verilir: 32,5 */
export const amount = (v: number | null | undefined) => num(v, v != null && Math.abs(v) < 100 && Math.abs(v) % 1 === 0.5 ? 1 : 0);

export function eur(v: number | null | undefined): string {
  if (v == null) return "—";
  const text = amount(v);
  return text.startsWith("−") ? `−€${text.slice(1)}` : `€${text}`;
}

export function pct(v: number | null | undefined, decimals = 0, sign = false): string {
  if (v == null) return "—";
  const text = num(Math.abs(v), decimals);
  const zero = !/[1-9]/.test(text);
  return `${zero ? "" : v < 0 ? "−" : sign ? "+" : ""}%${text}`;
}

/** Fiyat farkı: "+%14", "−%14"; yuvarlanınca sıfır kalan fark "aynı" */
export function change(v: number | null | undefined): string {
  const text = pct(v, 0, true);
  return text === "%0" ? "aynı" : text;
}

/** "2026-12-30" → yerel gün. new Date(metin) UTC sayar ve batıdaki saat dilimlerinde bir gün geri kayar. */
export function day(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y!, m! - 1, d!);
}

export const isDay = (label: string) => /^\d{4}-\d{2}-\d{2}/.test(label);

/** short: 30 Ara · day: 30 Ara Çar · long: 30 Aralık Çarşamba · month: Aralık 2026 */
export function date(iso: string, style: "short" | "day" | "long" | "month" = "short"): string {
  const d = day(iso);
  if (style === "month") return `${MONTHS_LONG[d.getMonth()]} ${d.getFullYear()}`;
  if (style === "long") return `${d.getDate()} ${MONTHS_LONG[d.getMonth()]} ${DAYS_LONG[d.getDay()]}`;
  return `${d.getDate()} ${MONTHS[d.getMonth()]}${style === "day" ? ` ${DAYS[d.getDay()]}` : ""}`;
}

export const weekday = (iso: string) => DAYS[day(iso).getDay()]!;

/** Hafta pazartesi başlar: 0 pazartesi … 6 pazar */
export const weekIndex = (iso: string) => (day(iso).getDay() + 6) % 7;

export const clock = (hour: number, minute: number) => `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;

/** Kaydedilen son verinin zamanı: "bugün 09:15", "28 Ara 21:40" */
export function when(ms: number, now = Date.now()): string {
  const d = new Date(ms), t = new Date(now);
  const time = clock(d.getHours(), d.getMinutes());
  return d.toDateString() === t.toDateString() ? `bugün ${time}` : `${d.getDate()} ${MONTHS[d.getMonth()]} ${time}`;
}

export function value(v: number | null | undefined, unit: string): string {
  if (v == null) return "veri yok";
  return unit === "eur" ? eur(v) : unit === "pct" ? pct(v) : unit === "score" ? num(v) : num(v, 2);
}
