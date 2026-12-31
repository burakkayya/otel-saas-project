import { router } from "expo-router";
import { Pressable, StyleSheet } from "react-native";

import { amount, change, date, day, eur } from "@/lib/format";
import { useTheme } from "@/lib/theme";
import type { NightRow } from "@/lib/types";
import { MonthGrid } from "./MonthGrid";
import { T } from "./Type";

const mix = (a: number[], b: number[], k: number) => `rgb(${a.map((v, i) => Math.round(v + (b[i]! - v) * k)).join(",")})`;

export function PriceCalendar({ rows }: { rows: NightRow[] }) {
  const theme = useTheme();
  return (
    <>
      <MonthGrid items={rows}>
        {(n) => {
          const gap = n.change ?? 0;
          return (
            <Pressable accessibilityRole="button" accessibilityLabel={`${date(n.date, "long")}: öneri ${eur(n.price)}, şu an ${eur(n.own)}, ${n.change == null ? "fiyat yok" : change(n.change)}`}
              onPress={() => router.navigate({ pathname: "/suggestion/[id]", params: { id: String(n.id) } })}
              style={[styles.day, { backgroundColor: mix(theme.calMid, gap > 0 ? theme.calUp : theme.calDown, Math.min(Math.abs(gap) / 15, 1) * 0.7) }]}>
              <T variant="small" center maxFontSizeMultiplier={1.2} style={[styles.tiny, { color: theme.calInk }]}>{day(n.date).getDate()}</T>
              <T variant="smallStrong" numeric center maxFontSizeMultiplier={1.15} numberOfLines={1} adjustsFontSizeToFit style={{ color: theme.calInk }}>{amount(n.price)}</T>
              <T variant="small" numeric center maxFontSizeMultiplier={1.15} numberOfLines={1} adjustsFontSizeToFit style={[styles.tiny, { color: theme.calInk }]}>{change(n.change)}</T>
            </Pressable>
          );
        }}
      </MonthGrid>
      <T variant="small" tone="muted" style={styles.note}>Rakamlar önerilen fiyattır (€). Yüzde, şu anki fiyatınıza farkıdır. Mercan günlerde yükseltin, mavi günlerde indirin.</T>
    </>
  );
}

const styles = StyleSheet.create({
  day: { minHeight: 62, borderRadius: 5, paddingVertical: 4, paddingHorizontal: 1, justifyContent: "space-between" },
  note: { paddingHorizontal: 10 },
  tiny: { fontSize: 12, lineHeight: 15 },
});
