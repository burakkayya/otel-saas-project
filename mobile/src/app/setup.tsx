import { router, useNavigation } from "expo-router";
import { useEffect } from "react";
import { StyleSheet, View } from "react-native";

import { useAct } from "@/lib/act";
import { screenFor } from "@/lib/routes";
import { useTheme } from "@/lib/theme";
import type { Setup as SetupData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Button } from "@/ui/Button";
import { Icon } from "@/ui/Icon";
import { Menu } from "@/ui/Menu";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Setup() {
  const theme = useTheme();
  const navigation = useNavigation();
  const setup = useData<SetupData>("/kurulum");
  const { act, busy } = useAct();
  const { reload } = setup;
  const preparing = setup.data?.preparing;
  useEffect(() => {
    if (!preparing) return;
    // Rakip fiyatları toplanırken: sıradaki istek öncekinin yanıtını bekler, yoksa yavaş bağlantıda hiçbir yanıt gösterilmez
    let live = true, timer: ReturnType<typeof setTimeout>;
    const next = () => { timer = setTimeout(async () => { await reload(); if (live) next(); }, 10_000); };
    next();
    return () => { live = false; clearTimeout(timer); };
  }, [preparing, reload]);
  return (
    <Screen from={setup}>
      {(d) => {
        const done = d.steps.filter((s) => s.done).length;
        return (
          <>
            <View style={styles.head}>
              <T variant="title">{d.hotel}</T>
              <T tone="ink2">{d.text}</T>
            </View>
            <View accessible accessibilityRole="progressbar" accessibilityLabel={`${d.steps.length} adımın ${done} tanesi tamam`} style={styles.head}>
              <View style={[styles.track, { backgroundColor: theme.surface3 }]}><View style={[styles.fill, { width: `${(done / d.steps.length) * 100}%`, backgroundColor: theme["series-1"] }]} /></View>
              <T variant="small" tone="muted">{done} / {d.steps.length} adım tamam</T>
            </View>
            <Menu items={d.steps.map((s) => ({
              title: s.title, sub: s.text, icon: s.done ? "check" : "arrow-right", to: screenFor(s.to) ?? undefined, done: s.done,
            }))} />
            <T variant="small" tone="muted">Bu adımları sonra da tamamlayabilirsiniz.</T>
            <Button kind="primary" label="Kurulumu bitir" busy={!!busy} onPress={() => void act({ path: "/kurulum", leave: () => { if (navigation.isFocused()) router.back(); } })} />
          </>
        );
      }}
    </Screen>
  );
}

const styles = StyleSheet.create({
  head: { gap: 5 },
  track: { height: 8, borderRadius: 4, overflow: "hidden" },
  fill: { height: 8, borderRadius: 4 },
});
