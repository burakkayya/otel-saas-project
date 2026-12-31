import { useCallback, useEffect, useRef, useState, type ComponentRef, type ReactNode, type RefObject } from "react";
import { AccessibilityInfo, ActivityIndicator, Keyboard, Platform, RefreshControl, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { when } from "@/lib/format";
import { RevealContext } from "@/lib/reveal";
import { useSession } from "@/lib/session";
import { hideSplash } from "@/lib/splash";
import { MAX_WIDTH, useTheme } from "@/lib/theme";
import type { Data } from "@/lib/useData";
import { Button } from "./Button";
import { Icon } from "./Icon";
import { T } from "./Type";

type FrameProps = { children: ReactNode; refreshing?: boolean; onRefresh?: () => void; testID?: string; bleed?: boolean };

/** Kaydırılan ekran gövdesi: başlık ve sekme çubuğunun payını sistem verir, geniş ekranda satırlar uzamaz.
 * bleed: başlıksız ekran, içerik durum çubuğunun altından başlar. Payı sistem verirse iPhone klavye kapanınca ekranı kaymış bırakır. */
export function Frame({ children, refreshing = false, onRefresh, testID, bleed }: FrameProps) {
  const theme = useTheme();
  const insets = useSafeAreaInsets();
  const box = useRef<ComponentRef<typeof View>>(null);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);
  const column = useRef<ComponentRef<typeof View>>(null);
  const covered = useCovered(box);
  const revealed = useRef(0);
  const reveal = useCallback((field: ComponentRef<typeof View>) => {
    if (Date.now() - revealed.current < 400) return; // birkaç alan birden hatalıysa ilki
    revealed.current = Date.now();
    if (column.current) field.measureLayout(column.current, (_x, y) => scroll.current?.scrollTo({ y: Math.max(0, y - 24), animated: true }));
  }, []);
  const body = (
    <ScrollView
      ref={scroll}
      testID={testID}
      style={{ backgroundColor: theme.bg }}
      contentInsetAdjustmentBehavior={bleed ? "never" : "automatic"}
      automaticallyAdjustKeyboardInsets
      keyboardShouldPersistTaps="handled"
      keyboardDismissMode={Platform.OS === "ios" ? "interactive" : "on-drag"}
      refreshControl={onRefresh ? <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={theme.muted} colors={[theme.brand]} progressBackgroundColor={theme.surface} /> : undefined}
      contentContainerStyle={[styles.content, { paddingLeft: Math.max(16, insets.left), paddingRight: Math.max(16, insets.right), paddingBottom: 32 + (Platform.OS === "android" || bleed ? insets.bottom : 0) }, bleed && styles.bleed]}
    >
      <View ref={column} collapsable={false} style={styles.column} onLayout={hideSplash}><RevealContext value={reveal}>{children}</RevealContext></View>
    </ScrollView>
  );
  // iPhone'da kaydırma alanı en dışta kalmalı: başlık ve sekme çubuğu ona göre davranır
  return Platform.OS === "ios" ? body : <View ref={box} collapsable={false} style={[styles.box, { backgroundColor: theme.bg, paddingBottom: covered }]}>{body}</View>;
}

/** Android'de klavyenin örttüğü yükseklik: alan küçülünce sistem yazılan kutuyu görünür tutar. iPhone bunu kendisi yapar. */
function useCovered(box: RefObject<ComponentRef<typeof View> | null>): number {
  const [covered, setCovered] = useState(0);
  useEffect(() => {
    if (Platform.OS === "ios") return;
    const show = Keyboard.addListener("keyboardDidShow", (e) => box.current?.measureInWindow((_x, y, _w, h) => setCovered(Math.max(0, y + h - e.endCoordinates.screenY))));
    const hide = Keyboard.addListener("keyboardDidHide", () => setCovered(0));
    return () => { show.remove(); hide.remove(); };
  }, [box]);
  return covered;
}

/** Veriyle çizilen ekran: yükleniyor, bağlantı yok ve eski veri durumları burada. controls: veri gelmese de duran seçimler. */
export function Screen<X>({ from, children, controls, testID }: { from: Data<X>; children: (data: X) => ReactNode; controls?: ReactNode; testID?: string }) {
  const { state } = useSession();
  return (
    <Frame refreshing={from.refreshing} onRefresh={() => void from.refresh()} testID={testID}>
      {state?.demo ? <Strip icon="info" text="Demo veri modu: otel adları, fiyatlar ve etkinlikler kurgusaldır." /> : null}
      {controls}
      {from.switching ? <ActivityIndicator accessibilityLabel="Yükleniyor" /> : null}
      {from.data != null ? (
        <>
          {from.error ? <Strip icon="alert" warn text={`${from.error.message} Gösterilen veri: ${when(from.at)}.`} />
            : from.late ? <Strip icon="refresh" text={`Gösterilen veri: ${when(from.at)}. Yenileniyor.`} /> : null}
          {children(from.data)}
        </>
      ) : from.loading ? (
        <View style={styles.center} accessible accessibilityLabel="Yükleniyor" accessibilityLiveRegion="polite"><ActivityIndicator size="large" /></View>
      ) : (
        <Empty icon="alert" title="Veri alınamadı" text={from.error?.message ?? "Beklenmeyen bir sorun oluştu."}>
          <Button label="Yeniden dene" icon="refresh" busy={from.refreshing} onPress={() => void from.refresh()} />
        </Empty>
      )}
    </Frame>
  );
}

export function Strip({ icon, text, warn, children }: { icon: string; text: string; warn?: boolean; children?: ReactNode }) {
  const theme = useTheme();
  const color = warn ? theme.warn : theme.ink2;
  useEffect(() => { if (warn) AccessibilityInfo.announceForAccessibility(text); }, [warn, text]);
  return (
    <View accessibilityRole={warn ? "alert" : undefined} style={[styles.strip, { backgroundColor: warn ? theme.warnBg : theme.surface3 }]}>
      <Icon name={icon} size={18} color={color} />
      <View style={styles.stripText}>
        <T variant="small" style={{ color }}>{text}</T>
        {children}
      </View>
    </View>
  );
}

export function Empty({ icon = "info", title, text, children }: { icon?: string; title: string; text: string; children?: ReactNode }) {
  const theme = useTheme();
  return (
    <View style={styles.empty}>
      <Icon name={icon} size={30} color={theme.muted} />
      <T variant="heading" center>{title}</T>
      <T tone="ink2" center>{text}</T>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { flex: 1 },
  content: { flexGrow: 1, paddingTop: 12, alignItems: "center" },
  bleed: { paddingTop: 0 },
  column: { width: "100%", maxWidth: MAX_WIDTH, flexGrow: 1, gap: 16 },
  center: { flex: 1, minHeight: 260, alignItems: "center", justifyContent: "center" },
  strip: { flexDirection: "row", gap: 10, borderRadius: 8, paddingHorizontal: 14, paddingVertical: 10, alignItems: "flex-start" },
  stripText: { flex: 1, gap: 4 },
  empty: { alignItems: "center", gap: 10, paddingVertical: 36, paddingHorizontal: 12 },
});
