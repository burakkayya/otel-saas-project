import type { ReactNode } from "react";
import { ActivityIndicator, Platform, RefreshControl, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { when } from "@/lib/format";
import { useSession } from "@/lib/session";
import { MAX_WIDTH, useTheme } from "@/lib/theme";
import type { Data } from "@/lib/useData";
import { Button } from "./Button";
import { Icon } from "./Icon";
import { T } from "./Type";

type FrameProps = { children: ReactNode; refreshing?: boolean; onRefresh?: () => void; testID?: string };

/** Kaydırılan ekran gövdesi: başlık ve sekme çubuğunun payını sistem verir, geniş ekranda satırlar uzamaz. */
export function Frame({ children, refreshing = false, onRefresh, testID }: FrameProps) {
  const theme = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <ScrollView
      testID={testID}
      style={{ backgroundColor: theme.bg }}
      contentInsetAdjustmentBehavior="automatic"
      automaticallyAdjustKeyboardInsets
      keyboardShouldPersistTaps="handled"
      keyboardDismissMode={Platform.OS === "ios" ? "interactive" : "on-drag"}
      refreshControl={onRefresh ? <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={theme.muted} colors={[theme.brand]} progressBackgroundColor={theme.surface} /> : undefined}
      contentContainerStyle={[styles.content, { paddingLeft: Math.max(16, insets.left), paddingRight: Math.max(16, insets.right), paddingBottom: 32 + (Platform.OS === "android" ? insets.bottom : 0) }]}
    >
      <View style={styles.column}>{children}</View>
    </ScrollView>
  );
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
          {from.error ? <Strip icon="alert" warn text={`${from.error.message} Gösterilen veri: ${when(from.at)}.`} /> : null}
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
  content: { flexGrow: 1, paddingTop: 12, alignItems: "center" },
  column: { width: "100%", maxWidth: MAX_WIDTH, flexGrow: 1, gap: 16 },
  center: { flex: 1, minHeight: 260, alignItems: "center", justifyContent: "center" },
  strip: { flexDirection: "row", gap: 10, borderRadius: 8, paddingHorizontal: 14, paddingVertical: 10, alignItems: "flex-start" },
  stripText: { flex: 1, gap: 4 },
  empty: { alignItems: "center", gap: 10, paddingVertical: 36, paddingHorizontal: 12 },
});
