import { useLocalSearchParams } from "expo-router";
import { View } from "react-native";

import type { Legal as Texts } from "@/lib/types";
import { useData } from "@/lib/useData";
import { More, MoreGroup } from "@/ui/Panel";
import { Screen, Strip } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Legal() {
  const { metin } = useLocalSearchParams<{ metin?: string }>();
  const texts = useData<Texts>("/yasal");
  return (
    <Screen from={texts}>
      {(d) => (
        <>
          {d.draft ? <Strip icon="alert" warn text={d.draft} /> : null}
          <MoreGroup>
            {d.pages.map((p) => (
              <More key={p.slug} title={p.title} open={p.slug === metin}>
                {p.parts.map((part) => (
                  <View key={part.title} style={{ gap: 3 }}>
                    <T variant="strong">{part.title}</T>
                    <T tone="ink2">{part.text}</T>
                  </View>
                ))}
              </More>
            ))}
          </MoreGroup>
        </>
      )}
    </Screen>
  );
}
