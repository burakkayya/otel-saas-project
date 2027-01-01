import { StyleSheet, View } from "react-native";

import { useTheme } from "@/lib/theme";
import { T } from "./Type";

/** Rakiplerin ortasından önerilen fiyata toplama tablosu; son satır toplamdır. */
export function Sum({ rows }: { rows: [string, string][] }) {
  const theme = useTheme();
  return (
    <View>
      {rows.map(([label, value], i) => {
        const total = i === rows.length - 1;
        return (
          <View key={label} accessible style={[styles.row, i > 0 && { borderTopWidth: total ? 1.5 : StyleSheet.hairlineWidth, borderTopColor: total ? theme.ink2 : theme.line }]}>
            <T variant={total ? "strong" : "body"} tone={total ? "ink" : "ink2"} style={styles.label}>{label}</T>
            <T variant="strong" numeric>{value}</T>
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", justifyContent: "space-between", gap: 16, paddingVertical: 8 },
  label: { flexShrink: 1 },
});
