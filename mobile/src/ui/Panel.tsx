import { useEffect, useState, type ReactNode } from "react";
import { Pressable, StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";

import { RADIUS, useTheme } from "@/lib/theme";
import type { SectionData } from "@/lib/types";
import { Blocks } from "./Blocks";
import { Icon } from "./Icon";
import { T } from "./Type";

export function Panel({ children, style, flush }: { children: ReactNode; style?: StyleProp<ViewStyle>; flush?: boolean }) {
  const theme = useTheme();
  return <View style={[styles.panel, { backgroundColor: theme.surface, borderColor: theme.line }, !flush && styles.pad, style]}>{children}</View>;
}

/** Yedi sütunlu takvim: dar telefonda hücreler parmağa yetecek kadar geniş kalsın. */
export const CALENDAR_PAD = { paddingHorizontal: 8 } as const;

export function Line() {
  const theme = useTheme();
  return <View style={{ height: StyleSheet.hairlineWidth, backgroundColor: theme.line }} />;
}

/** Ayrıntı: kapalı gelir, dokununca açılır. */
export function More({ title, hint, open: first = false, children }: { title: string; hint?: string | null; open?: boolean; children: ReactNode }) {
  const theme = useTheme();
  const [open, setOpen] = useState(first);
  useEffect(() => { if (first) setOpen(true); }, [first]); // kayıtta hatalı çıkan alan kapalı bölümde kalmaz
  return (
    <View>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={hint ? `${title}, ${hint}` : title}
        android_ripple={{ color: theme.surface3 }}
        onPress={() => setOpen(!open)}
        style={({ pressed }) => [styles.head, pressed && { backgroundColor: theme.surface2 }]}
      >
        <View style={styles.grow}>
          <T variant="strong">{title}</T>
          {hint ? <T variant="small" tone="muted">{hint}</T> : null}
        </View>
        <View style={{ transform: [{ rotate: open ? "270deg" : "90deg" }] }}><Icon name="chevron-right" color={theme.muted} /></View>
      </Pressable>
      {open ? <View style={styles.body}>{children}</View> : null}
    </View>
  );
}

export function MoreGroup({ children }: { children: ReactNode[] }) {
  const items = children.flat().filter(Boolean);
  if (!items.length) return null;
  return <Panel flush>{items.map((item, i) => <View key={i}>{i ? <Line /> : null}{item}</View>)}</Panel>;
}

export function Sections({ items }: { items: SectionData[] }) {
  return <MoreGroup>{items.map((s) => <More key={s.id} title={s.title} hint={s.hint}><Blocks items={s.blocks} /></More>)}</MoreGroup>;
}

const styles = StyleSheet.create({
  panel: { borderWidth: StyleSheet.hairlineWidth, borderRadius: RADIUS.l, overflow: "hidden" },
  pad: { padding: 18, gap: 12 },
  head: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 56, paddingHorizontal: 18, paddingVertical: 12 },
  grow: { flex: 1, gap: 1 },
  body: { paddingHorizontal: 18, paddingTop: 2, paddingBottom: 18, gap: 14 },
});
