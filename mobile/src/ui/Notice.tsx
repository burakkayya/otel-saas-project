import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AccessibilityInfo, Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { NIGHT } from "@/lib/theme";
import { Icon } from "./Icon";
import { T } from "./Type";

const Context = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useNotice = () => use(Context);

/** İşlem sonucu: altta kısa süre görünen şerit; ekran okuyucuya da söylenir. */
export function NoticeProvider({ children }: { children: ReactNode }) {
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const insets = useSafeAreaInsets();
  const show = useCallback((text: string, bad = false) => {
    clearTimeout(timer.current);
    setNote({ text, bad });
    AccessibilityInfo.announceForAccessibility(text);
    timer.current = setTimeout(() => setNote(null), Math.max(4000, text.length * 75));
  }, []);
  useEffect(() => () => clearTimeout(timer.current), []);
  const value = useMemo(() => show, [show]);
  return (
    <Context value={value}>
      {children}
      {note ? (
        <View pointerEvents="box-none" style={[styles.place, { bottom: insets.bottom + 72, left: insets.left + 16, right: insets.right + 16 }]}>
          <Pressable style={styles.note} onPress={() => setNote(null)} accessibilityLabel={note.text} accessibilityHint="Kapatmak için dokunun">
            <Icon name={note.bad ? "alert" : "check"} size={20} color={note.bad ? "#ffb09b" : "#7fe0bb"} />
            <T variant="small" style={styles.text}>{note.text}</T>
          </Pressable>
        </View>
      ) : null}
    </Context>
  );
}

const styles = StyleSheet.create({
  place: { position: "absolute", alignItems: "center" },
  note: { flexDirection: "row", alignItems: "center", gap: 10, backgroundColor: NIGHT, borderRadius: 10, paddingHorizontal: 16, paddingVertical: 14, maxWidth: 520, borderWidth: 1, borderColor: "#2a3866",
    shadowColor: "#000", shadowOpacity: 0.25, shadowRadius: 12, shadowOffset: { width: 0, height: 4 }, elevation: 6 },
  text: { color: "#fff", flexShrink: 1 },
});
