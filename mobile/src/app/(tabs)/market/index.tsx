import { useState } from "react";
import { FlatList, Pressable, StyleSheet, View } from "react-native";

import { date, day, eur, pct, weekday } from "@/lib/format";
import { useTheme } from "@/lib/theme";
import type { Market as MarketData, RivalNight } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Menu } from "@/ui/Menu";
import { Line, Panel, Sections } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Market() {
  const market = useData<MarketData>("/pazar?gun=30");
  return <Screen from={market} testID="pazar">{(d) => <Body data={d} />}</Screen>;
}

function Body({ data }: { data: MarketData }) {
  const theme = useTheme();
  const [picked, setPicked] = useState(0);
  const at = Math.min(picked, data.nights.length - 1);
  const night = data.nights[at];
  if (!night) return null;
  const priced = night.rivals.filter((r) => r.price != null);
  const top = Math.max(night.own ?? 0, ...priced.map((r) => r.price!), 1);
  const place = night.own == null ? -1 : priced.filter((r) => r.price! < night.own!).length;
  const converted = data.converted_note && night.rivals.some((r) => r.converted);
  const rows: (RivalNight | "own")[] = [...night.rivals];
  if (place >= 0) rows.splice(place, 0, "own");
  return (
    <>
      <T variant="title" accessibilityLiveRegion="polite">{night.head}</T>
      <FlatList
        horizontal
        data={data.nights}
        extraData={`${at}${theme.dark}`}
        keyExtractor={(n) => n.date}
        showsHorizontalScrollIndicator={false}
        style={styles.days}
        contentContainerStyle={styles.dayRow}
        accessibilityRole="radiogroup"
        accessibilityLabel="Gece seçin"
        renderItem={({ item, index }) => {
          const on = index === at;
          return (
            <Pressable accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={`${date(item.date, "long")}, ${eur(item.own)}`} onPress={() => setPicked(index)}
              style={[styles.day, { backgroundColor: on ? theme.ink : theme.surface, borderColor: on ? theme.ink : theme.line }]}>
              <T variant="small" center maxFontSizeMultiplier={1.4} style={{ color: on ? theme.bg : theme.muted }}>{weekday(item.date)}</T>
              <T variant="strong" center numeric maxFontSizeMultiplier={1.4} style={{ color: on ? theme.bg : theme.ink }}>{day(item.date).getDate()}</T>
            </Pressable>
          );
        }}
      />
      <Panel flush>
        {rows.map((r, i) => (
          <View key={r === "own" ? "own" : r.name}>
            {i ? <Line /> : null}
            {r === "own" ? (
              <Row name="Siz" price={night.own} top={top} own />
            ) : (
              <Row name={r.name} price={r.price} top={top} note={noteFor(r)} star={r.converted} closed={r.closed} />
            )}
          </View>
        ))}
      </Panel>
      {converted ? <T variant="small" tone="muted">* {data.converted_note}</T> : null}
      <Menu items={[
        { title: "Rakip listeniz", sub: "Harita, onay, yeni rakip", icon: "users", to: "/rivals", testID: "rakiplere-git" },
        { title: "Talep takvimi", sub: "Etkinlikler, tatiller, yoğun günler", icon: "calendar", to: "/demand" },
      ]} />
      <Sections items={data.sections} />
      <T variant="small" tone="muted">{data.available_note}</T>
    </>
  );
}

function noteFor(r: RivalNight): string {
  const parts = [];
  if (r.diff != null) parts.push(r.diff === 0 ? "sizinle aynı" : `sizden ${pct(Math.abs(r.diff))} ${r.diff > 0 ? "pahalı" : "ucuz"}`);
  if (r.available != null) parts.push(`kalan ${r.available} oda`);
  if (r.week != null) parts.push(`haftada ${pct(r.week, 0, true)}`);
  return parts.join(", ");
}

/** Bir otelin o geceki fiyatı; çubuk fiyatın büyüklüğünü gösterir. */
function Row({ name, price, top, note, own, star, closed }: { name: string; price: number | null; top: number; note?: string; own?: boolean; star?: boolean; closed?: boolean }) {
  const theme = useTheme();
  return (
    <View accessible style={[styles.row, own && { backgroundColor: theme.infoBg }]}>
      <View style={styles.names}>
        <T variant={own ? "strong" : "body"} tone={own ? "brand" : "ink"} style={styles.grow}>{name}{star ? " *" : ""}</T>
        <T variant="strong" numeric tone={own ? "brand" : price == null ? "muted" : "ink"}>{price == null ? (closed ? "Kapalı" : "Görülmedi") : eur(price)}</T>
      </View>
      {price != null ? <View style={[styles.bar, { width: `${Math.max((price / top) * 100, 1)}%`, backgroundColor: own ? theme["series-1"] : theme["series-3"] }]} /> : null}
      {note ? <T variant="small" tone="muted" numeric>{note}</T> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  days: { marginHorizontal: -16, flexGrow: 0 },
  dayRow: { paddingHorizontal: 16, gap: 8 },
  day: { minWidth: 52, minHeight: 58, borderWidth: 1, borderRadius: 8, justifyContent: "center", paddingHorizontal: 8, paddingVertical: 6 },
  row: { paddingHorizontal: 18, paddingVertical: 11, gap: 5 },
  names: { flexDirection: "row", gap: 12, alignItems: "baseline" },
  grow: { flex: 1 },
  bar: { height: 5, borderRadius: 3 },
});
