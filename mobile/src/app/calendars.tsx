import { useState } from "react";
import { StyleSheet, View } from "react-native";

import { confirm, useAct } from "@/lib/act";
import type { Rules } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Button } from "@/ui/Button";
import { Picker } from "@/ui/Choice";
import { Field } from "@/ui/Field";
import { Line, More, MoreGroup, Panel } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

const EMPTY = { label: "", url: "", units: "1" };
const NEW = { id: "", name: "Listede yok, adını yazacağım" };
const EMPTY_TYPE = { room: null as string | null, name: "", url: "", rooms: "" };

export default function Calendars() {
  const rules = useData<Rules>("/ayarlar");
  const { act, busy, fields } = useAct();
  const [form, setForm] = useState(EMPTY);
  const [missing, setMissing] = useState<string>();
  const [type, setType] = useState(EMPTY_TYPE);
  const [wrong, setWrong] = useState<{ url?: string; rooms?: string }>({});
  const addType = async (room: string) => {
    const rooms = Number(type.rooms);
    const errors = { url: type.url.trim() ? undefined : "Takvim bağlantısını yapıştırın.", rooms: /^\d+$/.test(type.rooms.trim()) && rooms >= 1 && rooms <= 500 ? undefined : "1 ile 500 arasında bir sayı yazın." };
    setWrong(errors);
    if (errors.url || errors.rooms) return;
    const done = await act({ path: "/takvimler/oda-tipi", body: { room_type: room ? Number(room) : null, new_room: type.name.trim(), url: type.url.trim(), rooms: type.rooms.trim() } });
    if (done) setType(EMPTY_TYPE);
    else await rules.reload();
  };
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
            <T variant="strong">{d.learning.title}</T>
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
            <T variant="heading">Oda tipinin tek bağlantısını ekleyin</T>
            <T tone="ink2">Kanal yöneticiniz her oda tipi için bir bağlantı veriyorsa en kolayı budur. Bu takvim yalnız “tip doldu ya da kapalı” der; kaç oda sattığınız ondan okunamaz.</T>
            <Picker label="Oda tipi" options={[...d.room_types, NEW]} value={type.room ?? d.room_types[0]?.id ?? ""} onChange={(room) => setType({ ...type, room })} />
            {(type.room ?? d.room_types[0]?.id ?? "") === "" ? <Field label="Yeni oda tipinin adı" value={type.name} onChangeText={(name) => setType({ ...type, name })} maxLength={200} testID="tip-adi" /> : null}
            <Field label="Bu tipten kaç odanız var?" value={type.rooms} onChangeText={(rooms) => setType({ ...type, rooms })} error={wrong.rooms} keyboardType="number-pad" maxLength={3} testID="tip-oda" />
            <Field label="Takvim bağlantısı" value={type.url} onChangeText={(url) => setType({ ...type, url })} error={wrong.url} autoCapitalize="none" autoCorrect={false} keyboardType="url" placeholder="https://…/deluxe.ics" testID="tip-adresi" />
            <Button label="Oda tipini bağla" testID="tip-ekle" busy={busy === "/takvimler/oda-tipi"} onPress={() => void addType(type.room ?? d.room_types[0]?.id ?? "")} />
          </Panel>
          <Panel>
            <T variant="heading">Oda oda bağlayın</T>
            <T tone="ink2">Her odanın ayrı bağlantısı varsa bunu seçin: öneriler kendi satışınızdan öğrenir.</T>
            <Field label="Takvim bağlantıları" help="Her satıra bir bağlantı; hepsini birlikte yapıştırabilirsiniz." multiline value={form.url} onChangeText={(url) => setForm({ ...form, url })}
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
