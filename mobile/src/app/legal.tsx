import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useRef } from "react";
import { View } from "react-native";

import { useSession } from "@/lib/session";
import type { Legal as Texts } from "@/lib/types";
import { useData } from "@/lib/useData";
import { More, MoreGroup } from "@/ui/Panel";
import { Screen, Strip } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Legal() {
  const { metin } = useLocalSearchParams<{ metin?: string }>();
  const texts = useData<Texts>("/yasal");
  // Metin açıkken oturum biterse altta dönülecek ekran kalmaz
  const { phase } = useSession();
  const signedIn = useRef(phase === "in");
  useEffect(() => { if (signedIn.current && phase === "out") router.replace("/sign-in"); }, [phase]);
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
