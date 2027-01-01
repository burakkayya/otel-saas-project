import { ActivityIndicator, Pressable, StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";

import { RADIUS, useTheme } from "@/lib/theme";
import { Icon } from "./Icon";
import { T } from "./Type";

type Props = {
  label: string; onPress: () => void; kind?: "primary" | "secondary" | "quiet" | "danger"; icon?: string; busy?: boolean; disabled?: boolean;
  accessibilityLabel?: string; accessibilityHint?: string; style?: StyleProp<ViewStyle>; testID?: string;
};

export function Button({ label, onPress, kind = "secondary", icon, busy, disabled, style, ...a11y }: Props) {
  const theme = useTheme();
  const look = {
    primary: { bg: theme.cta, fg: theme.onCta, line: theme.cta },
    secondary: { bg: theme.surface, fg: theme.ink, line: theme.line },
    quiet: { bg: "transparent", fg: theme.brand, line: "transparent" },
    danger: { bg: "transparent", fg: theme.bad, line: theme.bad },
  }[kind];
  const off = disabled || busy;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: !!off, busy: !!busy }}
      accessibilityLabel={a11y.accessibilityLabel ?? label}
      accessibilityHint={a11y.accessibilityHint}
      testID={a11y.testID}
      disabled={off}
      onPress={onPress}
      android_ripple={{ color: `${look.fg}22` }}
      style={({ pressed }) => [styles.button, { backgroundColor: look.bg, borderColor: look.line, opacity: disabled ? 0.5 : pressed ? 0.8 : 1 }, kind === "quiet" && styles.quiet, style]}
    >
      <View style={[styles.content, busy && styles.hidden]}>
        {icon ? <Icon name={icon} size={20} color={look.fg} /> : null}
        <T variant="strong" center style={{ color: look.fg, flexShrink: 1 }}>{label}</T>
      </View>
      {busy ? <ActivityIndicator style={StyleSheet.absoluteFill} color={look.fg} /> : null}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: { minHeight: 50, borderRadius: RADIUS.m, borderWidth: 1, paddingHorizontal: 18, paddingVertical: 11, justifyContent: "center", overflow: "hidden" },
  quiet: { paddingHorizontal: 8 },
  content: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8 },
  hidden: { opacity: 0 },
});
