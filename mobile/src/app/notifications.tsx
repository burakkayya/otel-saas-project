import { router, Stack } from "expo-router";
import { Pressable, StyleSheet, View } from "react-native";

import { useAct } from "@/lib/act";
import { screenFor } from "@/lib/routes";
import { useSession } from "@/lib/session";
import { useTheme } from "@/lib/theme";
import type { Notes } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Button } from "@/ui/Button";
import { Icon } from "@/ui/Icon";
import { Line, Panel } from "@/ui/Panel";
import { Empty, Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Notifications() {
  const theme = useTheme();
  const { state, setState } = useSession();
  const notes = useData<Notes>("/bildirimler");
  const { act, busy } = useAct();
  const readAll = () => void act({ path: "/bildirimler/okundu", after: async () => {
    if (state) setState({ ...state, unread: 0 });
    await notes.refresh();
  } });
  return (
    <>
      <Stack.Screen options={{ title: "Bildirimler" }} />
      <Screen from={notes} testID="bildirim-listesi">
        {(d) => (
          <>
            {d.notes.some((n) => !n.read) ? <Button label="Tümünü okundu say" icon="check" busy={!!busy} onPress={readAll} /> : null}
            <Panel flush>
              {d.notes.map((n, i) => {
                const to = screenFor(n.to);
                return (
                  <View key={n.id}>
                    {i ? <Line /> : null}
                    <Pressable disabled={!to} accessibilityRole={to ? "button" : undefined} accessibilityLabel={`${n.title}${n.read ? "" : ", okunmadı"}. ${n.body}. ${n.when}`}
                      android_ripple={{ color: theme.surface3 }} onPress={() => router.navigate(to as never)} style={styles.row}>
                      <View style={[styles.dot, { backgroundColor: n.read ? "transparent" : theme.cta }]} />
                      <View style={styles.grow}>
                        <T variant={n.read ? "body" : "strong"}>{n.title}</T>
                        <T variant="small" tone="ink2">{n.body}</T>
                        <T variant="small" tone="muted">{n.when}</T>
                      </View>
                      {to ? <Icon name="chevron-right" color={theme.muted} /> : null}
                    </Pressable>
                  </View>
                );
              })}
              {d.notes.length ? null : <Empty icon="bell" title="Bildirim yok" text="Önemli fiyat değişiklikleri ve haftalık özetler burada görünür." />}
            </Panel>
          </>
        )}
      </Screen>
    </>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", gap: 10, paddingVertical: 13, paddingLeft: 12, paddingRight: 18, alignItems: "center" },
  dot: { width: 9, height: 9, borderRadius: 5, alignSelf: "flex-start", marginTop: 8 },
  grow: { flex: 1, gap: 2 },
});
