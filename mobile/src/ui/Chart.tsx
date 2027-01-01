import { useMemo, useState } from "react";
import { StyleSheet, View, type GestureResponderEvent } from "react-native";
import Svg, { Circle, G, Line, Path, Rect, Text as SvgText } from "react-native-svg";

import { date, isDay, num, value } from "@/lib/format";
import { linePath, bandPath, ticks } from "@/lib/chart";
import { FONT, seriesColor, useTheme } from "@/lib/theme";
import type { ChartData } from "@/lib/types";
import { T } from "./Type";

const HEIGHT = 210, TOP = 10, BOTTOM = 26, LEFT = 44, RIGHT = 10;

/** Çizgi ve çubuk grafik. Dokunulan günün değerleri üstte yazar; renk açıklaması da odur. */
export function Chart({ data }: { data: ChartData }) {
  const theme = useTheme();
  const [width, setWidth] = useState(0);
  const { labels, series, kind, unit } = data;
  const today = useMemo(() => { const i = labels.indexOf(iso(new Date())); return i >= 0 ? i : labels.length - 1; }, [labels]);
  const [picked, setPicked] = useState<number | null>(null);
  const at = Math.min(picked ?? today, labels.length - 1);

  const scale = useMemo(() => {
    const stacks = kind === "bar" ? labels.map((_, i) => series.reduce((sum, s) => sum + (s.data[i] ?? 0), 0)) : series.flatMap((s) => s.data);
    const all = [...stacks, ...(data.band ? [...data.band.low, ...data.band.high] : []), ...(data.threshold ? [data.threshold.value] : [])].filter((v): v is number => v != null);
    const zero = kind === "bar" || unit === "pct" || unit === "score";
    return ticks(zero ? 0 : Math.min(...all), data.max ?? Math.max(...all));
  }, [data, kind, labels, series, unit]);

  if (!labels.length || !series.some((s) => s.data.some((v) => v != null))) return <T variant="small" tone="muted">Grafik için henüz veri yok.</T>;

  const plot = Math.max(width - LEFT - RIGHT, 1);
  const slot = plot / labels.length;
  const x = (i: number) => (kind === "bar" ? LEFT + slot * (i + 0.5) : LEFT + (labels.length > 1 ? (plot * i) / (labels.length - 1) : plot / 2));
  const lo = scale[0]!, hi = scale[scale.length - 1]!;
  const y = (v: number) => TOP + (HEIGHT - TOP - BOTTOM) * (1 - (v - lo) / (hi - lo || 1));
  const name = (i: number, long = false) => (isDay(labels[i]!) ? date(labels[i]!, long ? "day" : "short") : labels[i]!);
  const every = Math.max(1, Math.ceil(labels.length / Math.max(2, Math.floor(plot / 74))));
  const readout = series.map((s) => `${s.label} ${value(s.data[at], unit)}`).join(", ");
  const touch = (e: GestureResponderEvent) => {
    const px = e.nativeEvent.locationX - LEFT;
    setPicked(Math.max(0, Math.min(labels.length - 1, kind === "bar" ? Math.floor(px / slot) : Math.round((px / plot) * (labels.length - 1)))));
  };
  const move = (step: number) => setPicked(Math.max(0, Math.min(labels.length - 1, at + step)));

  return (
    <View
      accessible
      accessibilityRole="adjustable"
      accessibilityLabel={data.alt}
      accessibilityValue={{ text: `${name(at, true)}: ${readout}` }}
      accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
      onAccessibilityAction={(e) => move(e.nativeEvent.actionName === "increment" ? 1 : -1)}
      onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
    >
      <T variant="smallStrong">{name(at, true)}</T>
      <View style={styles.legend}>
        {series.map((s) => (
          <View key={s.label} style={styles.item}>
            <View style={[styles.swatch, kind === "bar" ? styles.square : null, { backgroundColor: seriesColor(theme, s.color) }]} />
            <T variant="small" tone="ink2">{s.label} <T variant="smallStrong" numeric>{value(s.data[at], unit)}</T></T>
          </View>
        ))}
        {data.band ? (
          <View style={styles.item}>
            <View style={[styles.square, { backgroundColor: seriesColor(theme, data.band.color), opacity: 0.3 }]} />
            <T variant="small" tone="ink2">{data.band.label} <T variant="smallStrong" numeric>{value(data.band.low[at], unit)}–{value(data.band.high[at], unit)}</T></T>
          </View>
        ) : null}
      </View>
      <View style={{ height: HEIGHT }} onStartShouldSetResponder={() => true} onMoveShouldSetResponder={() => true} onResponderTerminationRequest={() => true} onResponderGrant={touch} onResponderMove={touch}>
        {width > 0 ? (
          <Svg width={width} height={HEIGHT} pointerEvents="none">
            {scale.map((v) => (
              <G key={v}>
                <Line x1={LEFT} x2={width - RIGHT} y1={y(v)} y2={y(v)} stroke={theme.line} strokeWidth={1} />
                <SvgText x={LEFT - 8} y={y(v) + 4} fontSize={12} fontFamily={FONT.text} fill={theme.muted} textAnchor="end">{unit === "" && hi - lo < 5 ? num(v, 1) : value(v, unit === "" ? "score" : unit)}</SvgText>
              </G>
            ))}
            {labels.map((_, i) => (i % every === 0 && (i + every < labels.length || labels.length - 1 - i >= every * 0.6 || i === labels.length - 1) ? (
              <SvgText key={i} x={x(i)} y={HEIGHT - 7} fontSize={12} fontFamily={FONT.text} fill={theme.muted} textAnchor={i === 0 && kind === "line" ? "start" : x(i) > width - 34 ? "end" : "middle"}>{name(i)}</SvgText>
            ) : null))}
            {data.band ? <Path d={bandPath(data.band.low, data.band.high, x, y)} fill={seriesColor(theme, data.band.color)} opacity={0.16} /> : null}
            {kind === "bar" ? labels.map((_, i) => {
              let base = 0;
              return series.map((s) => {
                const v = s.data[i] ?? 0;
                if (!v) return null;
                const from = y(base), to = y((base += v));
                return <Rect key={`${i}${s.label}`} x={x(i) - Math.max(slot * 0.36, 1)} width={Math.max(slot * 0.72, 2)} y={to} height={Math.max(from - to - (series.length > 1 ? 1 : 0), 0.5)} rx={slot > 8 ? 2 : 0} fill={seriesColor(theme, s.color)} opacity={i === at ? 1 : 0.72} />;
              });
            }) : series.map((s) => <Path key={s.label} d={linePath(s.data, x, y)} stroke={seriesColor(theme, s.color)} strokeWidth={s.width ?? 2} strokeDasharray={s.dash ? "5 4" : undefined} strokeLinejoin="round" strokeLinecap="round" fill="none" />)}
            {data.threshold ? (
              <G>
                <Line x1={LEFT} x2={width - RIGHT} y1={y(data.threshold.value)} y2={y(data.threshold.value)} stroke={theme.ink2} strokeWidth={1.5} strokeDasharray="4 4" />
                <SvgText x={width - RIGHT} y={y(data.threshold.value) - 5} fontSize={12} fontFamily={FONT.semi} fill={theme.ink2} textAnchor="end">{data.threshold.label}</SvgText>
              </G>
            ) : null}
            {kind === "line" ? (
              <G>
                <Line x1={x(at)} x2={x(at)} y1={TOP} y2={HEIGHT - BOTTOM} stroke={theme.muted} strokeWidth={1} />
                {series.map((s) => (s.data[at] == null ? null : <Circle key={s.label} cx={x(at)} cy={y(s.data[at]!)} r={5} fill={seriesColor(theme, s.color)} stroke={theme.surface} strokeWidth={2} />))}
              </G>
            ) : null}
          </Svg>
        ) : null}
      </View>
    </View>
  );
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

const styles = StyleSheet.create({
  legend: { flexDirection: "row", flexWrap: "wrap", columnGap: 16, rowGap: 2, marginTop: 2, marginBottom: 10 },
  item: { flexDirection: "row", alignItems: "center", gap: 6 },
  swatch: { width: 14, height: 3, borderRadius: 2 },
  square: { width: 11, height: 11, borderRadius: 2 },
});
