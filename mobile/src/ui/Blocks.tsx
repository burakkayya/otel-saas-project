import { Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";

import { go } from "@/lib/go";
import { screenFor } from "@/lib/routes";
import { useTheme } from "@/lib/theme";
import type { BandData, Block, Fact, RowData, Step } from "@/lib/types";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { Chart } from "./Chart";
import { T } from "./Type";

/** Sunucunun kurduğu ayrıntı parçalarını telefonun bileşenleriyle çizer. */
export function Blocks({ items }: { items: Block[] }) {
  return <>{items.map((b, i) => <One key={i} block={b} />)}</>;
}

function One({ block: b }: { block: Block }) {
  if (b.t === "text") return <T variant={b.kind === "note" ? "small" : b.kind === "strong" ? "strong" : "body"} tone={b.kind === "note" ? "muted" : "ink"}>{b.text}</T>;
  if (b.t === "facts") return <Facts items={b.items} />;
  if (b.t === "rows") return <Rows items={b.items} />;
  if (b.t === "table") return <Table head={b.head} rows={b.rows} />;
  if (b.t === "steps") return <Steps items={b.items} />;
  if (b.t === "chart") return <Chart data={b} />;
  if (b.t === "band") return <Band data={b} />;
  if (b.t === "link") {
    const to = screenFor(b.to);
    return to ? <Button label={b.label} onPress={() => go(to)} style={styles.start} /> : null;
  }
  return null; // uygulamadan yeni bir sunucu parçası: atlanır
}

export function Facts({ items }: { items: Fact[] }) {
  return (
    <View style={styles.facts}>
      {items.map((f) => (
        <View key={f.label} style={styles.fact} accessible accessibilityLabel={[f.label, f.value, f.foot].filter(Boolean).join(", ")}>
          <T variant="small" tone="muted">{f.label}</T>
          <T variant="heading" numeric accessibilityRole="none">{f.value}</T>
          {f.foot ? <T variant="small" tone="muted">{f.foot}</T> : null}
        </View>
      ))}
    </View>
  );
}

function Rows({ items }: { items: RowData[] }) {
  const theme = useTheme();
  return (
    <View>
      {items.map((r, i) => {
        const to = screenFor(r.to);
        const inner = (
          <>
            <View style={styles.rowMain}>
              <T variant={r.strong || r.sub ? "strong" : "body"} tone={r.strong ? "brand" : "ink"}>{r.title}</T>
              {r.sub ? <T variant="small" tone="muted">{r.sub}</T> : null}
              {r.badge ? <View style={styles.rowBadge}><Badge {...r.badge} /></View> : null}
            </View>
            {r.value ? (
              <View style={styles.rowValue}>
                <T variant="strong" numeric tone={r.strong ? "brand" : "ink"} style={styles.right}>{r.value}</T>
                {r.note ? <T variant="small" tone="muted" style={styles.right}>{r.note}</T> : null}
              </View>
            ) : null}
          </>
        );
        const style = [styles.row, i > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: theme.line }];
        return to ? (
          <Pressable key={i} accessibilityRole="button" style={style} onPress={() => go(to)}>{inner}</Pressable>
        ) : (
          <View key={i} accessible style={style}>{inner}</View>
        );
      })}
    </View>
  );
}

/** İlk sütun yerinde durur, rakamlar yana kayar. Çok büyük yazıda adlar kesilmesin diye her satır alt alta yazılır. */
function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  const theme = useTheme();
  const scale = Math.max(1, useWindowDimensions().fontScale);
  const height = 48 * scale;
  const line = { borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: theme.line };
  const label = (r: string[]) => `${r[0]}: ${r.slice(1).map((v, k) => `${head[k + 1]} ${v}`).join(", ")}`;
  if (scale > 1.4) {
    return (
      <View>
        {rows.map((r, i) => (
          <View key={i} accessible accessibilityLabel={label(r)} style={[styles.stacked, line]}>
            <T variant="strong">{r[0]}</T>
            {r.slice(1).map((v, k) => (
              <View key={k} style={styles.between}>
                <T variant="small" tone="muted" style={styles.shrink}>{head[k + 1]}</T>
                <T variant="small" numeric>{v}</T>
              </View>
            ))}
          </View>
        ))}
      </View>
    );
  }
  const cell = (text: string, i: number, first: boolean, header: boolean) => (
    <View key={i} style={[styles.cell, line, { height }, first ? styles.first : { width: 92 * scale }]}>
      <T variant={header || first ? "smallStrong" : "small"} tone={header ? "muted" : "ink"} numeric={!first} numberOfLines={2} style={!first && styles.right}>{text}</T>
    </View>
  );
  return (
    <View style={styles.table}>
      <View style={styles.firstColumn}>{[head, ...rows].map((r, i) => cell(r[0]!, i, true, i === 0))}</View>
      <ScrollView horizontal showsHorizontalScrollIndicator style={styles.scroll}>
        <View>
          {[head, ...rows].map((r, i) => (
            <View key={i} style={styles.tableRow} accessible accessibilityLabel={i ? label(r) : undefined}>
              {r.slice(1).map((v, k) => cell(v, k, false, i === 0))}
            </View>
          ))}
        </View>
      </ScrollView>
    </View>
  );
}

/** Fiyatın adım adım oluşumu: her çubuk bir önceki toplamın bittiği yerden başlar. */
function Steps({ items }: { items: Step[] }) {
  const theme = useTheme();
  return (
    <View style={styles.steps}>
      {items.map((s, i) => (
        <View key={i} accessible accessibilityLabel={`${s.label}: ${s.value}`} style={styles.step}>
          <View style={styles.between}>
            <T variant={s.kind === "delta" ? "small" : "smallStrong"} style={styles.shrink}>{s.label}</T>
            <T variant="smallStrong" numeric tone={s.kind === "delta" ? (s.up ? "up" : "down") : "ink"}>{s.value}</T>
          </View>
          <View style={[styles.track, { backgroundColor: theme.surface3 }]}>
            <View style={{ position: "absolute", left: `${s.left}%`, width: `${Math.max(s.width, 0.8)}%`, height: "100%", borderRadius: 3,
              backgroundColor: s.kind === "base" ? theme["series-3"] : s.kind === "total" ? theme["series-1"] : s.up ? theme["series-2"] : theme["series-1"] }} />
          </View>
        </View>
      ))}
    </View>
  );
}

/** Bir aralık ve üstündeki işaretler: asıl işaretin yazısı altta, ötekinin üstte. */
export function Band({ data }: { data: BandData }) {
  const theme = useTheme();
  const room = 6 + 20 * Math.max(1, useWindowDimensions().fontScale); // işaret yazıları büyüyünce çubuğa binmez
  const points = [data.low, data.high, ...data.marks.map((m) => m.at)];
  const lo = Math.min(...points), hi = Math.max(...points), span = hi - lo || 1;
  const at = (v: number) => ((v - lo) / span) * 100;
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={data.alt} style={{ paddingVertical: room }}>
      <View style={[styles.bandTrack, { backgroundColor: theme.surface3 }]}>
        <View style={{ position: "absolute", left: `${at(data.low)}%`, right: `${100 - at(data.high)}%`, top: 0, bottom: 0, borderRadius: 5, backgroundColor: theme.infoBg, borderWidth: 1, borderColor: theme.brand }} />
        {data.marks.map((m) => (
          <View key={m.label} style={[styles.mark, { left: `${at(m.at)}%`, backgroundColor: m.main ? theme.cta : theme.ink2, borderColor: theme.surface }]} />
        ))}
      </View>
      {data.marks.map((m) => {
        const p = at(m.at); // yazı kenardan taşmasın: yakın olduğu kenara yaslanır
        return (
          <View key={m.label} style={[styles.markText, m.main ? styles.below : styles.above, p > 50 ? { right: 0, width: `${p + (100 - p)}%`, alignItems: p > 85 ? "flex-end" : "center", paddingLeft: `${Math.max(0, 2 * p - 100)}%` } : { left: 0, width: "100%", alignItems: p < 15 ? "flex-start" : "center", paddingRight: `${Math.max(0, 100 - 2 * p)}%` }]}>
            <T variant={m.main ? "smallStrong" : "small"} tone={m.main ? "ink" : "muted"} numeric>{m.label}</T>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  start: { alignSelf: "flex-start" },
  right: { textAlign: "right" },
  shrink: { flexShrink: 1 },
  facts: { flexDirection: "row", flexWrap: "wrap", columnGap: 20, rowGap: 16 },
  fact: { flexGrow: 1, flexBasis: 140 },
  row: { flexDirection: "row", alignItems: "center", gap: 14, paddingVertical: 11, minHeight: 48 },
  rowMain: { flex: 1, gap: 2 },
  rowBadge: { marginTop: 3 },
  rowValue: { alignItems: "flex-end", maxWidth: "45%" },
  table: { flexDirection: "row" },
  firstColumn: { width: "42%" },
  scroll: { flex: 1 },
  tableRow: { flexDirection: "row" },
  stacked: { paddingVertical: 10, gap: 4 },
  cell: { justifyContent: "center", paddingLeft: 10 },
  first: { paddingLeft: 0, paddingRight: 6 },
  steps: { gap: 12 },
  step: { gap: 5 },
  between: { flexDirection: "row", justifyContent: "space-between", gap: 12 },
  track: { height: 10, borderRadius: 3, overflow: "hidden" },
  bandTrack: { height: 14, borderRadius: 5, marginHorizontal: 8 },
  mark: { position: "absolute", top: -4, marginLeft: -11, width: 22, height: 22, borderRadius: 11, borderWidth: 3 },
  markText: { position: "absolute" },
  above: { top: 0 },
  below: { bottom: 0 },
});
