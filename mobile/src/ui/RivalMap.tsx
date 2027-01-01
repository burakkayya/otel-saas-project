import { useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";
import Svg, { Circle, G, SvgXml, Text as SvgText } from "react-native-svg";

import { request } from "@/lib/api";
import { num } from "@/lib/format";
import { FONT, RADIUS, useTheme } from "@/lib/theme";
import type { RivalMap as MapData } from "@/lib/types";
import { T } from "./Type";

/** Otelin gerçek çevresi. Zemin çizimi sunucudan gelir, işaretleri uygulama koyar. */
export function RivalMap({ map, at }: { map: MapData; at: number }) {
  const theme = useTheme();
  const [ground, setGround] = useState<{ svg: string; scale: number } | null>(null);
  const [failed, setFailed] = useState(false);
  const ready = ground?.scale === map.scale;
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (ready) return; // zemin gelmediyse ekran her yenilendiğinde (at) yeniden istenir
    let live = true;
    const done = (svg: string) => {
      if (!live) return;
      if (svg.startsWith("<svg")) setGround({ svg, scale: map.scale });
      setFailed(!svg.startsWith("<svg"));
    };
    request<string>("/rakipler/harita.svg", { text: true }).then(done, () => done(""));
    return () => { live = false; };
  }, [map.scale, at, ready]);
  const height = (width * map.h) / map.w;
  const far = map.points.filter((p) => p.far).length;
  return (
    <View style={styles.box}>
      <View testID={ready ? "harita" : undefined} accessible accessibilityRole="image" accessibilityLabel={`Harita: oteliniz ortada, çevresinde ${map.points.map((p) => `${p.rank}: ${p.name}, ${num(p.km, 1)} km`).join("; ")}`}
        onLayout={(e) => setWidth(e.nativeEvent.layout.width)} style={[styles.map, { height, backgroundColor: "#0c1c53" }]}>
        {ground && ready && width ? <View style={StyleSheet.absoluteFill}><SvgXml xml={ground.svg} width={width} height={height} /></View> : null}
        {width ? (
          <Svg width={width} height={height} viewBox={`${-map.w / 2} ${-map.h / 2} ${map.w} ${map.h}`} style={StyleSheet.absoluteFill}>
            {map.rings.map(([km, r]) => (
              <G key={km}>
                <Circle r={r} fill="none" stroke={theme.mapInk} strokeOpacity={0.45} strokeWidth={1} strokeDasharray="4 4" />
                <SvgText y={-r - 4} fontSize={11} fontFamily={FONT.semi} fill={theme.mapInk} stroke="#fff" strokeWidth={3} strokeOpacity={0.8} textAnchor="middle">{`${num(km, km < 1 ? 1 : 0)} km`}</SvgText>
                <SvgText y={-r - 4} fontSize={11} fontFamily={FONT.semi} fill={theme.mapInk} textAnchor="middle">{`${num(km, km < 1 ? 1 : 0)} km`}</SvgText>
              </G>
            ))}
            {map.labels.map((l) => (
              <G key={l.name}>
                <SvgText x={l.x} y={l.y + 4} fontSize={12} fontFamily={FONT.semi} fill={theme.mapInk} stroke="#fff" strokeWidth={3} strokeOpacity={0.8} textAnchor="middle">{l.name}</SvgText>
                <SvgText x={l.x} y={l.y + 4} fontSize={12} fontFamily={FONT.semi} fill={theme.mapInk} textAnchor="middle">{l.name}</SvgText>
              </G>
            ))}
            {map.points.map((p) => (
              <G key={p.rank}>
                <Circle cx={p.x} cy={p.y} r={13} fill="#fff" stroke="#0a1848" strokeWidth={2} strokeDasharray={p.far ? "3 3" : undefined} />
                <SvgText x={p.x} y={p.y + 4.5} fontSize={13} fontFamily={FONT.bold} fill="#0a1848" textAnchor="middle">{String(p.rank)}</SvgText>
              </G>
            ))}
            <Circle r={19} fill="#ff6f4e" stroke="#fff" strokeWidth={2.5} />
            <SvgText y={4.5} fontSize={13} fontFamily={FONT.bold} fill="#2b0a02" textAnchor="middle">Siz</SvgText>
          </Svg>
        ) : null}
      </View>
      {failed && !ready ? <T variant="small" tone="ink2">Harita zemini yüklenemedi. Yeniden denemek için ekranı aşağı çekin.</T> : null}
      <T variant="small" tone="muted">{far ? "Kesik çizgili oteller haritanın dışındadır. " : ""}Harita © OpenStreetMap katkıcıları</T>
    </View>
  );
}

const styles = StyleSheet.create({
  box: { gap: 6 },
  map: { width: "100%", borderRadius: RADIUS.l, overflow: "hidden" },
});
