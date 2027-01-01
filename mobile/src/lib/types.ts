/** Sunucunun /api/app/v1 yanıtları (app/app_view.py). */
export type Tone = "good" | "info" | "warn" | "bad" | "hot" | "down" | "";
export type BadgeData = { tone: Tone; icon: string; text: string };
export type RowData = { title: string; sub: string | null; value: string | null; note: string | null; badge: BadgeData | null; to: string | null; strong: boolean };
export type Fact = { label: string; value: string; foot: string | null };
export type Series = { label: string; data: (number | null)[]; color: string; dash?: boolean; width?: number; points?: boolean };
export type ChartData = {
  t: "chart"; kind: "line" | "bar"; labels: string[]; unit: string; series: Series[]; alt: string; max?: number;
  band?: { label: string; low: (number | null)[]; high: (number | null)[]; color: string };
  threshold?: { value: number; label: string };
};
export type BandData = { t: "band"; low: number; high: number; marks: { at: number; label: string; main: boolean }[]; alt: string };
export type Step = { label: string; kind: "base" | "delta" | "total"; left: number; width: number; up: boolean; value: string };
export type Block =
  | { t: "text"; text: string; kind: "p" | "note" | "strong" }
  | { t: "facts"; items: Fact[] }
  | { t: "rows"; items: RowData[] }
  | { t: "table"; head: string[]; rows: string[][] }
  | { t: "steps"; items: Step[] }
  | { t: "link"; label: string; to: string }
  | ChartData
  | BandData;
export type SectionData = { id: string; title: string; hint: string | null; blocks: Block[] };

export type State = {
  user: { name: string; email: string };
  hotel: { name: string; place: string; rooms: number | null };
  demo: boolean; unread: number; scan: string | null; support: string | null; // destek e-postası
};
export type Night = {
  id: number; look: "" | "raise" | "hot" | "lower" | "shut"; day: string; price: string; now: string; head: string; why: string | null;
  confidence: string; outcome: string; label: string; sum: [string, string][];
};
export type NightRow = {
  id: number; date: string; action: "raise" | "lower" | "hold" | "none"; own: number | null; price: number; change: number | null;
  why: string | null; outcome: BadgeData | null;
};
export type Today = {
  state: State; rooms: { name: string; title: string; nights: Night[] }[]; setup: boolean; ask_rooms: { total: number } | null;
  focus: { text: string; rows: NightRow[]; empty: { title: string; text: string } | null }; sections: SectionData[];
};
export type Suggestions = {
  categories: { id: string; name: string }[]; category: string | null; days: number; title: string; sub: string | null; rows: NightRow[]; help: string;
};
export type Suggestion = {
  id: number; date: string; room: string; price: string; now: string; head: string; why: string | null; drivers: { dir: "up" | "down"; text: string }[];
  badges: BadgeData[]; sum: [string, string][]; range: { title: string; band: BandData }; facts: Extract<Block, { t: "facts" }>; sections: SectionData[];
};
export type RivalNight = { name: string; price: number | null; available: number | null; closed: boolean; converted: boolean; week: number | null; diff: number | null };
export type Market = {
  days: number; nights: { date: string; head: string; own: number | null; median: number | null; rivals: RivalNight[] }[];
  converted_note: string | null; available_note: string; sections: SectionData[];
};
export type Rival = { id: number; rank: number; name: string; about: string; manual: boolean; price: number | null; raw: string | null; state: string | null };
export type RivalMap = {
  points: { name: string; rank: number; manual: boolean; km: number; far: boolean; x: number; y: number }[];
  labels: { name: string; x: number; y: number }[]; rings: [number, number][]; w: number; h: number; scale: number;
};
export type Rivals = {
  title: string; rivals: Rival[]; note: string; needs_board: boolean; used: number; max: number; radius: number;
  candidates: { id: number; name: string; km: number }[]; map: RivalMap | null; sections: SectionData[];
};
export type Demand = {
  place: string; days: { date: string; score: number | null; events: string[]; holiday: string | null }[];
  peaks: { date: string; why: string; badge: BadgeData }[]; sections: SectionData[];
};
export type Results = { answer: string; badge: BadgeData | null; blocks: Block[]; note: string; sections: SectionData[] };
export type Backtest = { answer: string; blocks: Block[]; note: string; sections: SectionData[]; days: number; lead: number };
export type Reports = { reports: { title: string; text: string; files: { label: string; name: string }[] }[] };
export type Option = { id: string; name: string; text?: string };
export type Rules = {
  values: Record<string, string>; strategies: Required<Option>[]; hotel_types: Option[]; boards: Option[];
  calendars: { id: number; label: string; units: number; error: string | null; text: string }[];
  room_types: Option[];
  learning: { title: string; text: string }; measuring: boolean | null; average: { rooms: number | null; total: number | null; text: string } | null;
};
export type RoomTypes = { options: Option[]; rooms: { id: number; name: string; category: string; check: boolean; diff: string }[]; help: string[] };
export type Subscription = { name: string; badge: BadgeData | null; lines: string[]; can_cancel: boolean };
export type Setup = { hotel: string; preparing: boolean; text: string; steps: { title: string; text: string; done: boolean; to: string }[] };
export type Notes = { notes: { id: number; title: string; body: string; level: string; read: boolean; when: string; to: string | null }[] };
export type Legal = { draft: string | null; pages: { slug: string; title: string; parts: { title: string; text: string }[] }[] };
export type Done = { message: string; failed?: string[] }; // failed: eklenemeyen takvim adresleri
