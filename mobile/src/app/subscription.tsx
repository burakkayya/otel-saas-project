import { View } from "react-native";

import { confirm, useAct } from "@/lib/act";
import type { Subscription as SubscriptionData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Panel } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

/** Yalnız durum ve iptal. Fiyat, satın alma ve ödeme sayfası bağlantısı bilerek yok (mağaza kuralları). */
export default function Subscription() {
  const plan = useData<SubscriptionData>("/abonelik");
  const { act, busy } = useAct();
  return (
    <Screen from={plan}>
      {(d) => (
        <>
          <Panel>
            <View style={{ gap: 6 }}>
              <T variant="title">{d.name}</T>
              {d.badge ? <Badge {...d.badge} /> : null}
              {d.lines.map((line) => <T key={line} tone="ink2">{line}</T>)}
            </View>
          </Panel>
          {d.can_cancel ? (
            <Button kind="danger" label="Aboneliği iptal et" busy={!!busy}
              onPress={() => confirm("Abonelik iptal edilsin mi?", "Verileriniz iptalden sonra 30 gün saklanır.", "İptal et", () => void act({ path: "/abonelik/iptal", after: plan.refresh }))} />
          ) : null}
        </>
      )}
    </Screen>
  );
}
