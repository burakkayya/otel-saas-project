import { Stack, useLocalSearchParams } from "expo-router";
import { StyleSheet, View } from "react-native";

import { useTheme } from "@/lib/theme";
import type { Suggestion } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Badge } from "@/ui/Badge";
import { Band, Blocks } from "@/ui/Blocks";
import { Icon } from "@/ui/Icon";
import { Panel, Sections } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { Sum } from "@/ui/Sum";
import { T } from "@/ui/Type";

export default function SuggestionScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const theme = useTheme();
  const one = useData<Suggestion>(`/oneriler/${id}`);
  return (
    <>
      <Stack.Screen options={{ title: one.data?.date ?? "Öneri" }} />
      <Screen from={one} testID="oneri">
        {(d) => (
          <>
            <View style={styles.head}>
              <T variant="smallStrong" tone="ink2">{d.room}</T>
              <T variant="hero" numeric>{d.price}</T>
              <T tone="muted">{d.now}</T>
              <T variant="title" style={styles.top}>{d.head}</T>
              {d.why ? <T tone="ink2">{d.why}.</T> : null}
              <View style={styles.badges}>{d.badges.map((b) => <Badge key={b.text} {...b} />)}</View>
            </View>
            {d.drivers.length ? (
              <Panel>
                {d.drivers.map((r) => (
                  <View key={r.text} accessible accessibilityLabel={`${r.dir === "up" ? "Yukarı çeken" : "Aşağı çeken"}: ${r.text}`} style={styles.driver}>
                    <Icon name={r.dir} size={20} width={2.4} color={theme[r.dir]} />
                    <T style={styles.grow}>{r.text}</T>
                  </View>
                ))}
              </Panel>
            ) : null}
            <Panel><Sum rows={d.sum} /></Panel>
            <Panel>
              <T variant="strong">{d.range.title}</T>
              <Band data={d.range.band} />
              <Blocks items={[d.facts]} />
            </Panel>
            <Sections items={d.sections} />
          </>
        )}
      </Screen>
    </>
  );
}

const styles = StyleSheet.create({
  head: { gap: 2 },
  top: { marginTop: 8 },
  badges: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 10 },
  driver: { flexDirection: "row", gap: 10, alignItems: "flex-start" },
  grow: { flex: 1 },
});
