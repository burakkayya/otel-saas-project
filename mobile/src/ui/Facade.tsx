import { memo, useEffect, useRef } from "react";
import { FlatList, Pressable, StyleSheet, useWindowDimensions, View } from "react-native";
import Svg, { G, Path } from "react-native-svg";

import { LAMPS, useTheme, type Theme } from "@/lib/theme";
import type { Night } from "@/lib/types";
import { T } from "./Type";

const WIDTH = 98;
const slats = (xs: number[]) => xs.map((x) => [12, 20.4, 28.8, 37.2, 45.6, 54, 62.4, 70.8].map((y) => `M${x} ${y}h9`).join("")).join("");
const SHUTTERS = slats([10, 67]), CLOSED = slats([27.5, 49]);
const RAILS = [8, 15.8, 23.6, 31.4, 39.2, 47, 54.8, 62.6, 70.4, 78.2].map((x) => `M${x} 80v24`).join("");

/** Otelin cephesi: her pencere bir gece. Işığın rengi ne yapılacağını, tabela fiyatı söyler. */
export function Facade({ nights, selected, onSelect, room }: { nights: Night[]; selected: number; onSelect: (i: number) => void; room: string }) {
  const theme = useTheme();
  const list = useRef<FlatList<Night>>(null);
  const scale = Math.min(useWindowDimensions().fontScale, 1.5);
  const width = WIDTH * Math.max(1, scale * 0.9);
  // Başka oda ya da yeni gün: seçili gece görünür kalır. Sessiz yenileme, kaydırılmış şeridi yerinden oynatmaz
  const start = useRef(0);
  start.current = Math.max(0, selected - 1) * width;
  useEffect(() => { list.current?.scrollToOffset({ offset: start.current, animated: false }); }, [room, nights[0]?.day, nights.length]);
  return (
    <FlatList
      ref={list}
      testID="cephe"
      horizontal
      data={nights}
      keyExtractor={(n) => String(n.id)}
      extraData={`${selected}${theme.dark}`}
      showsHorizontalScrollIndicator={false}
      initialNumToRender={6}
      windowSize={5}
      getItemLayout={(_, index) => ({ length: width, offset: width * index, index })}
      style={[styles.wall, { backgroundColor: theme.wall, borderColor: theme.edge }]}
      contentContainerStyle={styles.row}
      accessibilityRole="list"
      accessibilityLabel="Geceler: bir pencere seçin"
      renderItem={({ item, index }) => <Window night={item} index={index} on={index === selected} width={width} theme={theme} onSelect={onSelect} />}
    />
  );
}

const Window = memo(function Window({ night, index, on, width, theme: t, onSelect }: { night: Night; index: number; on: boolean; width: number; theme: Theme; onSelect: (i: number) => void }) {
  const lamp = LAMPS[night.look];
  return (
    <Pressable testID={`pencere-${index}`} accessibilityRole="button" accessibilityState={{ selected: on }} accessibilityLabel={night.label} onPress={() => onSelect(index)} style={[styles.window, { width }]}>
      <T variant={on ? "smallStrong" : "small"} center maxFontSizeMultiplier={1.5} style={{ color: on ? t.up : t.ink2 }}>{night.day}</T>
      <Svg width={86} height={126} viewBox="0 0 86 126">
        <Path d="M7 4h66l8 8v70h-66l-8-8zM6 108h74l9 12h-74z" fill={t.shade} opacity={t.shadeOpacity} />
        <Path d="M20 1h46v80H20z" fill={t.frame} />
        {night.look === "shut" ? (
          <G>
            <Path d="M24 5h18.4v74H24zM43.6 5H62v74H43.6z" fill={t.shut} />
            <Path d={CLOSED} stroke={t.shut2} strokeWidth={1.6} />
          </G>
        ) : (
          <G>
            <Path d="M24 6h38v72H24z" fill={lamp ?? t.off} />
            {lamp ? <Path d="M24 6h11.4q-1 40-7.6 72H24zM62 6H50.6q1 40 7.6 72H62z" fill="#fff" opacity={0.5} /> : null}
            <Path d="M24 50 62 13v15L24 68z" fill="#fff" opacity={0.06} />
            <Path d="M43 6v72M24 27.5h38" stroke={t.frame} strokeWidth={2.6} />
            <Path d="M8 5h13v74H8zM65 5h13v74H65z" fill={t.shut} />
            <Path d={SHUTTERS} stroke={t.shut2} strokeWidth={1.6} />
          </G>
        )}
        <Path d={RAILS} stroke={t.iron} strokeWidth={1.5} />
        <Path d="M7 80h72" stroke={t.iron} strokeWidth={2.6} />
        <Path d="M4 102h78v7H4z" fill={t.frame} />
        <Path d="M4 109h78v3H4z" fill={t.sill} />
      </Svg>
      <View style={[styles.plate, { backgroundColor: on ? t.cta : t.plate, borderColor: on ? t.cta : t.iron }]}>
        <T variant="strong" numeric center maxFontSizeMultiplier={1.5} style={{ color: on ? t.onCta : t.plateInk }}>{night.price}</T>
      </View>
    </Pressable>
  );
});

const KEYS = [["#ffd98a", "Yükseltin"], ["#ff9a5e", "%15'ten çok yükseltin"], ["#7fa6ff", "İndirin"]] as const;

export function FacadeKey({ closed }: { closed: boolean }) {
  const theme = useTheme();
  const keys: (readonly [string, string])[] = [...KEYS, [theme.off, "Fiyatınız uygun"], ...(closed ? [[theme.shut, "Satışta görünmüyor"] as const] : [])];
  return (
    <View style={styles.keys}>
      {keys.map(([color, text]) => (
        <View key={text} style={styles.key}>
          <View style={[styles.dot, { backgroundColor: color, borderColor: theme.muted }]} />
          <T variant="small" tone="ink2">{text}</T>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  wall: { marginHorizontal: -16, borderTopWidth: 1, borderBottomWidth: 1, flexGrow: 0 },
  row: { paddingHorizontal: 10, paddingTop: 12, paddingBottom: 14 },
  window: { alignItems: "center", gap: 4 },
  plate: { position: "absolute", bottom: 12, minWidth: 64, borderWidth: 1.5, borderRadius: 4, paddingHorizontal: 7, paddingVertical: 1 },
  keys: { flexDirection: "row", flexWrap: "wrap", columnGap: 16, rowGap: 6 },
  key: { flexDirection: "row", alignItems: "center", gap: 6 },
  dot: { width: 13, height: 13, borderRadius: 3, borderWidth: StyleSheet.hairlineWidth },
});
