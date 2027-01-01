import type { ReactNode } from "react";
import { StyleSheet, View } from "react-native";

import { date, day, weekIndex } from "@/lib/format";
import { T } from "./Type";

const WEEK = ["Pt", "Sa", "Ça", "Pe", "Cu", "Ct", "Pz"];

/** Ay ay takvim: hafta pazartesi başlar, eksik günler boş kalır. */
export function MonthGrid<X extends { date: string }>({ items, children }: { items: X[]; children: (item: X) => ReactNode }) {
  const months = new Map<string, X[]>();
  for (const item of items) {
    const key = item.date.slice(0, 7);
    months.set(key, [...(months.get(key) ?? []), item]);
  }
  return (
    <View style={styles.months}>
      {[...months.entries()].map(([key, list]) => {
        const cells: (X | null)[] = Array.from({ length: weekIndex(list[0]!.date) }, () => null);
        let before = day(list[0]!.date).getDate() - 1;
        for (const item of list) {
          const now = day(item.date).getDate();
          for (let gap = before + 1; gap < now; gap++) cells.push(null);
          cells.push(item);
          before = now;
        }
        while (cells.length % 7) cells.push(null);
        return (
          <View key={key} style={styles.month}>
            <T variant="heading" style={styles.name}>{date(`${key}-01`, "month")}</T>
            <View style={styles.week} importantForAccessibility="no-hide-descendants" accessibilityElementsHidden>
              {WEEK.map((w) => <T key={w} variant="small" tone="muted" center style={styles.cell} maxFontSizeMultiplier={1.3}>{w}</T>)}
            </View>
            {Array.from({ length: cells.length / 7 }, (_, w) => (
              <View key={w} style={styles.week}>
                {cells.slice(w * 7, w * 7 + 7).map((c, i) => <View key={i} style={styles.cell}>{c ? children(c) : null}</View>)}
              </View>
            ))}
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  months: { gap: 22 },
  month: { gap: 3 },
  name: { paddingHorizontal: 10 },
  week: { flexDirection: "row", gap: 2 },
  cell: { flex: 1 },
});
