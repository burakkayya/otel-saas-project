import { router } from "expo-router";
import { Pressable, StyleSheet, View } from "react-native";

import { useTheme } from "@/lib/theme";
import { Icon } from "./Icon";
import { Line, Panel } from "./Panel";
import { T } from "./Type";

export type MenuItem = { title: string; sub?: string; icon: string; to?: string; onPress?: () => void; bad?: boolean; done?: boolean; testID?: string };

/** Başka ekrana giden satırlar. */
export function Menu({ items }: { items: MenuItem[] }) {
  const theme = useTheme();
  return (
    <Panel flush>
      {items.map((m, i) => (
        <View key={m.title}>
          {i ? <Line /> : null}
          <Pressable testID={m.testID} accessibilityRole="button" accessibilityLabel={[m.title, m.done ? "tamam" : null, m.sub].filter(Boolean).join(", ")} android_ripple={{ color: theme.surface3 }}
            onPress={m.onPress ?? (() => router.navigate(m.to as never))} style={({ pressed }) => [styles.row, pressed && { backgroundColor: theme.surface2 }]}>
            <Icon name={m.icon} size={22} color={m.bad ? theme.bad : theme.ink2} />
            <View style={styles.text}>
              <T variant="strong" tone={m.bad ? "bad" : "ink"}>{m.title}</T>
              {m.sub ? <T variant="small" tone="muted">{m.sub}</T> : null}
            </View>
            {m.done ? <T variant="smallStrong" tone="good">Tamam</T> : null}
            {m.to ? <Icon name="chevron-right" color={theme.muted} /> : null}
          </Pressable>
        </View>
      ))}
    </Panel>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 14, minHeight: 58, paddingHorizontal: 18, paddingVertical: 11 },
  text: { flex: 1, gap: 1 },
});
