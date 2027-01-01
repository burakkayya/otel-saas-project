import { router } from "expo-router";
import { Pressable, StyleSheet, View } from "react-native";

import { change as gap, date, eur } from "@/lib/format";
import { useTheme } from "@/lib/theme";
import type { NightRow as Night } from "@/lib/types";
import { Badge } from "./Badge";
import { Icon } from "./Icon";
import { T } from "./Type";

const WORDS = { raise: "Yükseltin", lower: "İndirin", hold: "Koruyun", none: "Önerilen" } as const;

/** Listede bir gece: hangi gün, ne yapmalı, hangi fiyat, neden. */
export function NightRow({ night: n, short }: { night: Night; short?: boolean }) {
  const theme = useTheme();
  const change = n.action === "raise" || n.action === "lower";
  const tone = n.action === "raise" ? "up" : n.action === "lower" ? "down" : "ink2";
  const price = n.action === "hold" && n.own != null ? n.own : n.price;
  return (
    <Pressable
      testID={`gece-${n.date}`}
      accessibilityRole="button"
      accessibilityLabel={[date(n.date, "long"), change ? `${WORDS[n.action]}: şu an ${eur(n.own)}, önerilen ${eur(n.price)}` : `${WORDS[n.action]}, ${eur(price)}`, n.why, n.outcome?.text].filter(Boolean).join(". ")}
      android_ripple={{ color: theme.surface3 }}
      onPress={() => router.navigate({ pathname: "/suggestion/[id]", params: { id: String(n.id) } })}
      style={({ pressed }) => [styles.row, pressed && { backgroundColor: theme.surface2 }]}
    >
      <View style={styles.main}>
        <View style={styles.top}>
          <T variant="strong">{date(n.date, "day")}</T>
          <View style={styles.word}>
            {change ? <Icon name={n.action === "raise" ? "up" : "down"} size={16} width={2.6} color={theme[tone]} /> : null}
            <T variant="smallStrong" tone={tone}>{WORDS[n.action]}</T>
          </View>
        </View>
        {n.why ? <T variant="small" tone="ink2" numberOfLines={short ? 3 : 2}>{n.why}</T> : null}
        {n.outcome ? <View style={styles.badge}><Badge {...n.outcome} /></View> : null}
      </View>
      <View style={styles.price}>
        <T variant="heading" numeric accessibilityRole="none">{eur(price)}</T>
        {change ? <T variant="small" tone="muted" numeric>{eur(n.own)}, {gap(n.change)}</T> : null}
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: 14, rowGap: 4, minHeight: 64, paddingHorizontal: 18, paddingVertical: 12 },
  main: { flexGrow: 1, flexShrink: 1, flexBasis: 170, gap: 3 },
  top: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: 12 },
  word: { flexDirection: "row", alignItems: "center", gap: 3 },
  badge: { marginTop: 3 },
  price: { alignItems: "flex-end" },
});
