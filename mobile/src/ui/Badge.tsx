import { StyleSheet, View } from "react-native";

import { useTheme } from "@/lib/theme";
import type { BadgeData } from "@/lib/types";
import { Icon } from "./Icon";
import { T } from "./Type";

/** Renk tek başına anlam taşımaz: her rozette simge ve yazı vardır. */
export function Badge({ tone, icon, text }: BadgeData) {
  const t = useTheme();
  const [fg, bg] = {
    good: [t.good, t.goodBg], info: [t.info, t.infoBg], down: [t.info, t.infoBg], warn: [t.warn, t.warnBg], bad: [t.bad, t.badBg], hot: [t.hot, t.hotBg], "": [t.ink2, t.surface3],
  }[tone] as [string, string];
  return (
    <View style={[styles.badge, { backgroundColor: bg }]}>
      <Icon name={icon} size={14} color={fg} width={2.4} />
      <T variant="smallStrong" style={{ color: fg, flexShrink: 1 }}>{text}</T>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: { flexDirection: "row", alignItems: "center", alignSelf: "flex-start", gap: 5, borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, maxWidth: "100%" },
});
