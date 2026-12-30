import { View } from "react-native";

import { useAct } from "@/lib/act";
import type { RoomTypes as RoomTypesData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Badge } from "@/ui/Badge";
import { Picker } from "@/ui/Choice";
import { More, MoreGroup, Panel } from "@/ui/Panel";
import { Empty, Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function RoomTypes() {
  const types = useData<RoomTypesData>("/oda-tipleri");
  const { act } = useAct();
  return (
    <Screen from={types}>
      {(d) => (
        <>
          <T tone="ink2">Her odanın önerisi, en ucuz odanıza göre farkından hesaplanır.</T>
          {d.rooms.map((r) => (
            <Panel key={r.id}>
              <View style={{ gap: 4 }}>
                <T variant="heading">{r.name}</T>
                <T variant="small" tone="muted">{r.diff}</T>
                {r.check ? <Badge tone="warn" icon="alert" text="Kontrol edin" /> : null}
              </View>
              <Picker label="Basamağı" title={r.name} options={d.options} value={r.category} onChange={(category) => { if (category !== r.category) void act({ path: `/oda-tipleri/${r.id}`, body: { category }, after: types.refresh }); }} />
            </Panel>
          ))}
          {d.rooms.length ? (
            <MoreGroup>{[<More key="nasil" title="Basamaklar nasıl belirlendi?">{d.help.map((text) => <T key={text}>{text}</T>)}</More>]}</MoreGroup>
          ) : <Panel><Empty icon="bed" title="Oda tipi bulunamadı" text="Satış kanalında listelenen odalarınız ilk taramada burada görünür." /></Panel>}
        </>
      )}
    </Screen>
  );
}
