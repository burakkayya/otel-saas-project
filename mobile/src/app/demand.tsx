import { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import { date, day, num } from "@/lib/format";
import { useTheme } from "@/lib/theme";
import type { Demand as DemandData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Badge } from "@/ui/Badge";
import { MonthGrid } from "@/ui/MonthGrid";
import { CALENDAR_PAD, Line, Panel, Sections } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

const LEVELS = [25, 40, 55, 62, 70];
const level = (score: number) => LEVELS.filter((l) => score >= l).length;

export default function Demand() {
  const demand = useData<DemandData>("/talep");
  return <Screen from={demand} testID="talep">{(d) => <Body data={d} />}</Screen>;
}

function Body({ data }: { data: DemandData }) {
  const theme = useTheme();
  const [picked, setPicked] = useState(0);
  const chosen = data.days[picked];
  const about = (d: DemandData["days"][number]) => [...d.events, d.holiday].filter(Boolean).join(", ");
  return (
    <>
      <T variant="title">{`${data.place} için talep`}</T>
      {chosen ? (
        <Panel style={CALENDAR_PAD}>
          <View accessible accessibilityLiveRegion="polite" style={styles.chosen}>
            <T variant="strong">{date(chosen.date, "long")}</T>
            <T tone="ink2">{chosen.score == null ? "Talep puanı henüz hesaplanmadı." : `Talep ${num(chosen.score)} / 100${chosen.score >= 55 ? ", yüksek" : chosen.score < 40 ? ", düşük" : ", normal"}.`}{about(chosen) ? ` ${about(chosen)}.` : ""}</T>
          </View>
          <Line />
          <MonthGrid items={data.days.map((d, index) => ({ ...d, index }))}>
            {(d) => {
              const l = d.score == null ? -1 : level(d.score);
              const ink = l < 0 ? theme.muted : theme.heatInk[l]!;
              return (
                <Pressable accessibilityRole="button" accessibilityState={{ selected: d.index === picked }} accessibilityLabel={`${date(d.date, "long")}: talep ${num(d.score)}${about(d) ? `, ${about(d)}` : ""}`}
                  onPress={() => setPicked(d.index)} style={[styles.day, { backgroundColor: l < 0 ? theme.surface2 : theme.heat[l], borderColor: d.index === picked ? theme.ink : "transparent" }]}>
                  <T variant="smallStrong" center maxFontSizeMultiplier={1.3} style={{ color: ink }}>{day(d.date).getDate()}</T>
                  <View style={[styles.dot, { backgroundColor: d.events.length || d.holiday ? ink : "transparent" }]} />
                </Pressable>
              );
            }}
          </MonthGrid>
          <View style={styles.key} accessible accessibilityLabel="Mavi günlerde talep düşük, mercan günlerde yüksek. Noktalı günlerde etkinlik ya da tatil var.">
            <T variant="small" tone="muted">Düşük</T>
            {theme.heat.map((c) => <View key={c} style={[styles.swatch, { backgroundColor: c }]} />)}
            <T variant="small" tone="muted">Yüksek</T>
            <View style={[styles.dot, { backgroundColor: theme.ink, marginLeft: 12 }]} />
            <T variant="small" tone="muted">Etkinlik ya da tatil</T>
          </View>
        </Panel>
      ) : null}
      <Panel flush>
        <View style={styles.head}><T variant="heading">En hareketli günler</T></View>
        {data.peaks.map((p) => (
          <View key={p.date}>
            <Line />
            <View accessible style={styles.peak}>
              <View style={styles.grow}>
                <T variant="strong">{date(p.date, "day")}</T>
                <T variant="small" tone="ink2">{p.why}</T>
              </View>
              <Badge {...p.badge} />
            </View>
          </View>
        ))}
        {data.peaks.length ? null : <View style={styles.head}><T tone="ink2">Önümüzdeki 60 günde talebin öne çıktığı bir gün yok.</T></View>}
      </Panel>
      <Sections items={data.sections} />
    </>
  );
}

const styles = StyleSheet.create({
  chosen: { gap: 2, minHeight: 48, paddingHorizontal: 10 },
  day: { minHeight: 48, borderRadius: 5, alignItems: "center", justifyContent: "center", borderWidth: 2, gap: 2 },
  dot: { width: 6, height: 6, borderRadius: 3 },
  key: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 5, paddingHorizontal: 10 },
  swatch: { width: 18, height: 12, borderRadius: 2 },
  head: { paddingHorizontal: 18, paddingVertical: 14 },
  peak: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: 12, rowGap: 6, paddingHorizontal: 18, paddingVertical: 11 },
  grow: { flexGrow: 1, flexShrink: 1, flexBasis: 170 },
});
