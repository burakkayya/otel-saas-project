import { StyleSheet, View } from "react-native";

import { confirm, useAct } from "@/lib/act";
import { eur, num } from "@/lib/format";
import type { Rival, Rivals as RivalsData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { router } from "expo-router";
import { Badge } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Picker } from "@/ui/Choice";
import { Line, More, MoreGroup, Panel, Sections } from "@/ui/Panel";
import { RivalMap } from "@/ui/RivalMap";
import { Empty, Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Rivals() {
  const rivals = useData<RivalsData>("/rakipler");
  const { act, busy } = useAct();
  const decide = (r: Rival, verdict: "confirmed" | "rejected") => void act({ path: `/rakipler/${r.id}/karar`, body: { verdict }, after: rivals.refresh });
  return (
    <Screen from={rivals} testID="rakipler">
      {(d) => (
        <>
          <View style={styles.head}>
            <T variant="title">{d.title}</T>
            <T tone="ink2">Gerçek rakibiniz mi? Onaylayın ya da çıkarın.</T>
          </View>
          {d.map ? <RivalMap map={d.map} /> : null}
          <Panel flush>
            {d.rivals.map((r, i) => (
              <View key={r.id}>
                {i ? <Line /> : null}
                <View style={styles.row}>
                  <View style={styles.top}>
                    <T variant="strong" style={styles.grow}>{r.rank}. {r.name}</T>
                    <T variant="strong" numeric>{eur(r.price)}</T>
                  </View>
                  <View style={styles.top}>
                    <T variant="small" tone="muted" style={styles.grow}>{r.about}</T>
                    {r.raw ? <T variant="small" tone="muted">{r.raw}</T> : null}
                  </View>
                  <View style={styles.acts}>
                    {r.state ? <Badge tone="good" icon="check" text={r.state} /> : <Button label="Onayla" accessibilityLabel={`${r.name} rakibimiz, onayla`} disabled={!!busy} onPress={() => decide(r, "confirmed")} style={styles.small} />}
                    <Button kind="quiet" label="Çıkar" accessibilityLabel={`${r.name} rakibimiz değil, çıkar`} disabled={!!busy} style={styles.small}
                      onPress={() => confirm("Rakip çıkarılsın mı?", `${r.name} rakip setinizden çıkar ve bir daha önerilmez.`, "Çıkar", () => decide(r, "rejected"))} />
                  </View>
                </View>
              </View>
            ))}
            {d.rivals.length ? null : <Empty title="Rakip listeniz boş" text="Aşağıdan rakip ekleyin ya da listeyi yeniden oluşturun." />}
          </Panel>
          <T variant="small" tone="muted">{d.note}</T>
          {d.needs_board ? <Button label="Fiyatınızın neyi kapsadığını seçin" onPress={() => router.push("/price-rules")} /> : null}
          <MoreGroup>
            {[
              <More key="ekle" title="Rakip ekleyin" hint={`${d.used} / ${d.max} kullanılıyor`}>
                {d.candidates.length ? (
                  <>
                    <T variant="small" tone="muted">{`Size en çok benzeyen oteller üstte. Arama ${d.radius} km içinde yapılır.`}</T>
                    <Picker label="Otel seçin" options={d.candidates.map((c) => ({ id: String(c.id), name: c.name, text: `${num(c.km, 1)} km` }))} value={null}
                      onChange={(id) => void act({ path: "/rakipler", body: { id: Number(id) }, after: rivals.refresh })} />
                  </>
                ) : <T tone="ink2">Bölgede eklenebilecek başka otel bulunamadı.</T>}
              </More>,
              <More key="yenile" title="Listeyi yeniden oluştur" hint="Onayladıklarınız ve ekledikleriniz korunur">
                <T tone="ink2">Rakipler bugünkü verilerle yeniden seçilir.</T>
                <Button label="Yeniden oluştur" icon="refresh" busy={busy === "/rakipler/yenile"} onPress={() => void act({ path: "/rakipler/yenile", after: rivals.refresh })} />
              </More>,
            ]}
          </MoreGroup>
          <Sections items={d.sections} />
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  head: { gap: 3 },
  row: { paddingHorizontal: 18, paddingVertical: 12, gap: 3 },
  top: { flexDirection: "row", gap: 12, alignItems: "baseline" },
  grow: { flex: 1 },
  acts: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8, marginTop: 5 },
  small: { minHeight: 48, paddingHorizontal: 16 },
});
