import { useState } from "react";
import { StyleSheet, View } from "react-native";

import { confirm, useAct } from "@/lib/act";
import type { Rules } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Button } from "@/ui/Button";
import { Field } from "@/ui/Field";
import { Line, More, MoreGroup, Panel } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

const EMPTY = { label: "", url: "", units: "1" };

export default function Calendars() {
  const rules = useData<Rules>("/ayarlar");
  const { act, busy, fields } = useAct();
  const [form, setForm] = useState(EMPTY);
  const [missing, setMissing] = useState<string>();
  const add = async () => {
    setMissing(form.url.trim() ? undefined : "En az bir takvim bağlantısı yapıştırın.");
    if (!form.url.trim()) return;
    const done = await act({ path: "/takvimler", body: { label: form.label.trim(), url: form.url, units: Number(form.units) || 1 } });
    if (done) setForm(done.failed?.length ? { ...form, url: done.failed.join("\n") } : EMPTY); // okunamayan adres düzeltilsin diye kalır
    else await rules.reload(); // yanıt yolda kaybolduysa bile eklenen takvim listede görünür
  };
  return (
    <Screen from={rules} testID="takvimler">
      {(d) => (
        <>
          <T tone="ink2">Booking.com, Airbnb gibi kanalların verdiği .ics bağlantısını ekleyin; dolu geceleriniz saatte bir okunur. Kapalı gece her zaman satış demek değildir.</T>
          <Panel>
            <T variant="strong">{d.learning.on ? "Öneriler kendi satışınızdan öğreniyor." : "Öneriler henüz kendi satışınızdan öğrenmiyor."}</T>
            <T tone="ink2">{d.learning.text}</T>
          </Panel>
          {d.calendars.length ? (
            <Panel flush>
              {d.calendars.map((c, i) => (
                <View key={c.id}>
                  {i ? <Line /> : null}
                  <View style={styles.row}>
                    <View style={styles.grow}>
                      <T variant="strong">{c.label}</T>
                      <T variant="small" tone={c.error ? "warn" : "muted"}>{`${c.units} oda, ${c.error ?? c.text}`}</T>
                    </View>
                    <Button kind="quiet" label="Kaldır" accessibilityLabel={`${c.label} takvimini kaldır`} disabled={!!busy}
                      onPress={() => confirm("Takvim kaldırılsın mı?", `${c.label} artık okunmaz.`, "Kaldır", () => void act({ path: `/takvimler/${c.id}`, method: "DELETE" }))} />
                  </View>
                </View>
              ))}
            </Panel>
          ) : null}
          <Panel>
            <T variant="heading">Takvim ekleyin</T>
            <Field label="Takvim bağlantıları" help="Her satıra bir bağlantı. Oda oda bağlıyorsanız hepsini birlikte yapıştırabilirsiniz." multiline value={form.url} onChangeText={(url) => setForm({ ...form, url })}
              error={missing ?? fields.url} autoCapitalize="none" autoCorrect={false} keyboardType="url" placeholder="https://…/oda-1.ics" testID="takvim-adresi" />
            <Field label="Ad (isteğe bağlı)" value={form.label} onChangeText={(label) => setForm({ ...form, label })} maxLength={50} placeholder="Deniz manzaralı oda" />
            <Field label="Her takvimdeki oda sayısı" value={form.units} onChangeText={(units) => setForm({ ...form, units })} error={fields.units} keyboardType="number-pad" maxLength={3} />
            <Button kind="primary" label="Takvim ekle" busy={busy === "/takvimler"} onPress={() => void add()} />
          </Panel>
          {d.measuring != null ? (
            <MoreGroup>
              {[
                <More key="olcum" title="Karşılaştırma ve deneme geceleri" hint={d.measuring ? "Açık" : "Kapalı"}>
                  <T variant="strong">Karşılaştırma geceleri</T>
                  <T tone="ink2">İlk iki ay sekiz haftada bir, sonra on altı haftada bir, hafta içi ve hafta sonu için ayrı ayrı kurayla seçilir. O gecelerde kendi fiyatınızda kalırsınız; önerilerin işe yarayıp yaramadığı bu gecelerle ölçülür.</T>
                  <T variant="strong">Deneme geceleri</T>
                  <T tone="ink2">Diğer gecelerde öneri kurayla biraz yukarıda ya da biraz aşağıda tutulur (en çok %8). Fiyat değişince satışınızın ne kadar değiştiği böyle daha çabuk öğrenilir. Bayram ve özel geceler kuraya girmez.</T>
                  <Button label={d.measuring ? "Bu geceleri kapat" : "Bu geceleri aç"} busy={busy === "/olcum"} onPress={() => void act({ path: "/olcum", body: { on: !d.measuring } })} />
                </More>,
              ]}
            </MoreGroup>
          ) : null}
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 10, paddingLeft: 18, paddingRight: 6, paddingVertical: 8 },
  grow: { flex: 1 },
});
