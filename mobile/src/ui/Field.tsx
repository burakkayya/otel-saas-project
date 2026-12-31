import { useEffect, useRef, useState, type ComponentRef, type Ref } from "react";
import { AccessibilityInfo, Platform, Pressable, StyleSheet, TextInput, View, type TextInputProps } from "react-native";

import { useReveal } from "@/lib/reveal";
import { FONT, RADIUS, useTheme } from "@/lib/theme";
import { Icon } from "./Icon";
import { T } from "./Type";

type Props = TextInputProps & { label: string; help?: string; error?: string; secret?: boolean; ref?: Ref<ComponentRef<typeof TextInput>> };

export function Field({ label, help, error, secret, multiline, style, ref, ...input }: Props) {
  const theme = useTheme();
  const [focus, setFocus] = useState(false);
  const [shown, setShown] = useState(false);
  const box = useRef<ComponentRef<typeof View>>(null);
  const reveal = useReveal();
  useEffect(() => {
    if (!error) return;
    if (box.current) reveal(box.current);
    if (Platform.OS === "ios") AccessibilityInfo.announceForAccessibility(`${label}: ${error}`); // Android canlı bölgeyi kendisi okur
  }, [error, label, reveal]);
  return (
    <View ref={box} collapsable={false} style={styles.field}>
      <T variant="smallStrong">{label}</T>
      <View style={[styles.box, { backgroundColor: theme.surface, borderColor: error ? theme.bad : focus ? theme.brand : theme.muted, borderWidth: error || focus ? 2 : 1, padding: error || focus ? 0 : 1 }]}>
        <TextInput
          ref={ref}
          {...input}
          multiline={multiline}
          accessibilityLabel={label}
          accessibilityHint={error ?? help}
          secureTextEntry={secret && !shown}
          placeholderTextColor={theme.muted}
          selectionColor={theme.brand}
          onFocus={(e) => { setFocus(true); input.onFocus?.(e); }}
          onBlur={(e) => { setFocus(false); input.onBlur?.(e); }}
          style={[styles.input, { color: theme.ink }, multiline && styles.multiline, style]}
        />
        {secret ? (
          <Pressable accessibilityRole="button" accessibilityLabel={shown ? "Parolayı gizle" : "Parolayı göster"} onPress={() => setShown(!shown)} style={styles.eye}>
            <T variant="smallStrong" tone="brand">{shown ? "Gizle" : "Göster"}</T>
          </Pressable>
        ) : null}
      </View>
      {error ? (
        <View testID={`${input.testID}-hata`} style={styles.error} accessibilityLiveRegion="polite"><Icon name="alert" size={16} color={theme.bad} /><T variant="small" tone="bad" style={styles.grow}>{error}</T></View>
      ) : help ? <T variant="small" tone="muted">{help}</T> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: 6 },
  box: { flexDirection: "row", alignItems: "center", borderRadius: RADIUS.m },
  input: { flex: 1, minHeight: 48, paddingHorizontal: 13, paddingVertical: 10, fontFamily: FONT.text, fontSize: 16 },
  multiline: { minHeight: 96, textAlignVertical: "top" },
  eye: { minHeight: 48, paddingHorizontal: 14, justifyContent: "center" },
  error: { flexDirection: "row", gap: 6, alignItems: "center" },
  grow: { flex: 1 },
});
