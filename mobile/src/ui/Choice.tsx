import { useState, type ReactNode } from "react";
import { Modal, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { SafeAreaProvider, useSafeAreaInsets } from "react-native-safe-area-context";

import { MAX_WIDTH, RADIUS, useTheme } from "@/lib/theme";
import type { Option } from "@/lib/types";
import { Icon } from "./Icon";
import { T } from "./Type";

/** İki ya da üç kısa seçenek: yan yana düğmeler. */
export function Segments({ options, value, onChange, label }: { options: Option[]; value: string; onChange: (id: string) => void; label: string }) {
  const theme = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={[styles.segments, { backgroundColor: theme.surface3 }]}>
      {options.map((o) => {
        const on = o.id === value;
        return (
          <Pressable key={o.id} accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={o.name} onPress={() => onChange(o.id)}
            style={[styles.segment, on && { backgroundColor: theme.surface, borderColor: theme.line }]}>
            <T variant="smallStrong" center tone={on ? "ink" : "ink2"}>{o.name}</T>
          </Pressable>
        );
      })}
    </View>
  );
}

/** Uzunluğu değişen adlar (oda tipleri): yana kayan düğmeler. */
export function Chips({ options, value, onChange, label }: { options: Option[]; value: string; onChange: (id: string) => void; label: string }) {
  const theme = useTheme();
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={styles.chips} contentContainerStyle={styles.chipRow} accessibilityRole="radiogroup" accessibilityLabel={label}>
      {options.map((o) => {
        const on = o.id === value;
        return (
          <Pressable key={o.id} accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={o.name} onPress={() => onChange(o.id)}
            style={[styles.chip, { backgroundColor: on ? theme.ink : theme.surface, borderColor: on ? theme.ink : theme.line }]}>
            <T variant="smallStrong" style={{ color: on ? theme.bg : theme.ink }}>{o.name}</T>
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

/** Uzun liste: dokununca telefonun kendi alt sayfasında açılır. */
export function Picker({ label, options, value, onChange, help, title, trigger }: {
  label: string; options: Option[]; value: string | null; onChange: (id: string) => void; help?: string; title?: string; trigger?: (open: () => void) => ReactNode;
}) {
  const theme = useTheme();
  const [open, setOpen] = useState(false);
  const chosen = options.find((o) => o.id === value)?.name ?? "Seçin";
  return (
    <View style={styles.field}>
      {trigger ? trigger(() => setOpen(true)) : (
        <>
          <T variant="smallStrong">{label}</T>
          <Pressable accessibilityRole="button" accessibilityLabel={`${label}: ${chosen}`} accessibilityHint="Seçenekleri açar" onPress={() => setOpen(true)}
            style={[styles.trigger, { backgroundColor: theme.surface, borderColor: theme.muted }]}>
            <T style={styles.grow}>{chosen}</T>
            <View style={styles.down}><Icon name="chevron-right" color={theme.muted} /></View>
          </Pressable>
          {help ? <T variant="small" tone="muted">{help}</T> : null}
        </>
      )}
      <Modal visible={open} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setOpen(false)}>
        <SafeAreaProvider>
          <Sheet title={title ?? label} onClose={() => setOpen(false)}>
            {options.map((o) => {
              const on = o.id === value;
              return (
                <Pressable key={o.id} accessibilityRole="radio" accessibilityState={{ checked: on }} android_ripple={{ color: theme.surface3 }}
                  onPress={() => { setOpen(false); onChange(o.id); }} style={[styles.option, { borderBottomColor: theme.line }]}>
                  <View style={styles.grow}>
                    <T variant={on ? "strong" : "body"}>{o.name}</T>
                    {o.text ? <T variant="small" tone="muted">{o.text}</T> : null}
                  </View>
                  {on ? <Icon name="check" color={theme.brand} width={2.6} /> : null}
                </Pressable>
              );
            })}
          </Sheet>
        </SafeAreaProvider>
      </Modal>
    </View>
  );
}

function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const theme = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.sheet, { backgroundColor: theme.bg, paddingTop: insets.top }]}>
      <View style={styles.sheetHead}>
        <T variant="heading" style={styles.grow}>{title}</T>
        <Pressable accessibilityRole="button" accessibilityLabel="Kapat" onPress={onClose} style={styles.close}><Icon name="x" size={24} color={theme.ink} /></Pressable>
      </View>
      <ScrollView contentContainerStyle={[styles.sheetBody, { paddingBottom: insets.bottom + 24 }]}>{children}</ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: 6 },
  grow: { flex: 1 },
  segments: { flexDirection: "row", borderRadius: RADIUS.m, padding: 3 },
  segment: { flex: 1, minHeight: 48, borderRadius: 6, alignItems: "center", justifyContent: "center", paddingHorizontal: 8, paddingVertical: 6, borderWidth: StyleSheet.hairlineWidth, borderColor: "transparent" },
  chips: { marginHorizontal: -16, flexGrow: 0 },
  chipRow: { paddingHorizontal: 16, gap: 8 },
  chip: { minHeight: 44, borderRadius: 22, borderWidth: 1, paddingHorizontal: 16, paddingVertical: 8, justifyContent: "center" },
  trigger: { flexDirection: "row", alignItems: "center", minHeight: 50, borderRadius: RADIUS.m, borderWidth: 1, paddingHorizontal: 14, paddingVertical: 10, gap: 10 },
  down: { transform: [{ rotate: "90deg" }] },
  sheet: { flex: 1 },
  sheetHead: { flexDirection: "row", alignItems: "center", paddingLeft: 20, paddingRight: 8, paddingVertical: 8 },
  close: { width: 48, height: 48, alignItems: "center", justifyContent: "center" },
  sheetBody: { paddingHorizontal: 20, width: "100%", maxWidth: MAX_WIDTH, alignSelf: "center" },
  option: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 56, paddingVertical: 12, borderBottomWidth: StyleSheet.hairlineWidth },
});
