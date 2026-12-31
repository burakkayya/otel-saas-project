import { router } from "expo-router";
import { useState } from "react";
import { Pressable, StyleSheet, View, type KeyboardTypeOptions } from "react-native";

import { useAct } from "@/lib/act";
import { useTheme } from "@/lib/theme";
import type { Rules } from "@/lib/types";
import { useData } from "@/lib/useData";
import { AverageRooms } from "@/ui/AverageRooms";
import { Button } from "@/ui/Button";
import { Picker } from "@/ui/Choice";
import { Field } from "@/ui/Field";
import { More, MoreGroup, Panel } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

const STARS = ["0", "1", "2", "3", "4", "5"].map((id) => ({ id, name: id === "0" ? "Yıldızı yok" : `${id} yıldız` }));

export default function PriceRules() {
  const rules = useData<Rules>("/ayarlar");
  return <Screen from={rules} testID="kurallar">{(d) => <Form rules={d} />}</Screen>;
}

function Form({ rules }: { rules: Rules }) {
  const theme = useTheme();
  const { act, busy, fields } = useAct();
  // Yalnız dokunulan alanlar tutulur ve gönderilir: telefondaki eski kopyadan açılan form, sitede yapılan değişikliği geri almaz
  const [edits, setEdits] = useState<Record<string, string>>({});
  // Kayıttan sonra yenileme başarısız olursa kaydedilen değerler görünür kalır; yeni veri gelince yerini ona bırakır
  const [saved, setSaved] = useState<{ over: Rules; values: Record<string, string> } | null>(null);
  const base = saved?.over === rules ? saved.values : rules.values;
  const form = { ...base, ...edits };
  const set = (name: string) => (value: string) => setEdits((e) => ({ ...e, [name]: value }));
  const save = () => void act({
    path: "/ayarlar", body: { values: edits },
    after: () => {
      setSaved({ over: rules, values: { ...base, ...edits } });
      setEdits((now) => Object.fromEntries(Object.entries(now).filter(([name, value]) => edits[name] !== value)));
    },
  });
  const field = (name: string, label: string, help?: string, keyboardType: KeyboardTypeOptions = "decimal-pad") => (
    <Field label={label} help={help} value={form[name] ?? ""} onChangeText={set(name)} error={fields[name]} keyboardType={keyboardType} testID={name} />
  );
  const type = rules.hotel_types.find((o) => o.id === form.hotel_type)?.name;
  const advanced = !!(fields.floor_below_p25_pct || fields.ceiling_margin_pct || fields.tolerance_pct);
  return (
    <>
      <Panel>
        <View>
          <T variant="heading">Fiyat sınırlarınız</T>
          <T tone="ink2">Öneriler bu aralığın dışına çıkmaz. Boş bırakırsanız sınırı rakip fiyatları belirler.</T>
        </View>
        <View style={styles.two}>
          <View style={styles.half}>{field("min_price_eur", "En düşük fiyat (€)")}</View>
          <View style={styles.half}>{field("max_price_eur", "En yüksek fiyat (€)")}</View>
        </View>
      </Panel>
      <Panel>
        <View>
          <T variant="heading">Dolu bir odanın size gideri</T>
          <T tone="ink2">Bir oda bir gece satıldığında cebinizden çıkan para: temizlik, çamaşır, kahvaltı, elektrik. Komisyonu eklemeyin.</T>
        </View>
        {field("room_cost_eur", "Gecelik gider (€)", "Boş bırakırsanız fiyatınızın %20'si sayılır. Doluluk takvimleriniz bağlıyken kullanılır.")}
      </Panel>
      <Panel>
        <T variant="heading">Öneriler ne kadar cesur olsun?</T>
        <View accessibilityRole="radiogroup" style={styles.options}>
          {rules.strategies.map((s) => {
            const on = form.strategy === s.id;
            return (
              <Pressable key={s.id} accessibilityRole="radio" accessibilityState={{ checked: on }} accessibilityLabel={`${s.name}. ${s.text}`} onPress={() => set("strategy")(s.id)}
                style={[styles.option, { borderColor: on ? theme.brand : theme.line, borderWidth: on ? 2 : 1, padding: on ? 12 : 13 }]}>
                <View style={[styles.radio, { borderColor: on ? theme.brand : theme.muted }]}>{on ? <View style={[styles.dot, { backgroundColor: theme.brand }]} /> : null}</View>
                <View style={styles.grow}>
                  <T variant="strong">{s.name}</T>
                  <T variant="small" tone="ink2">{s.text}</T>
                </View>
              </Pressable>
            );
          })}
        </View>
      </Panel>
      <MoreGroup>
        {[
          <More key="otel" title="Otel bilgileri" hint={[type, Number(form.star_rating) ? `${form.star_rating} yıldız` : null, form.room_count ? `${form.room_count} oda` : "oda sayısı girilmedi"].filter(Boolean).join(", ")} open={!!fields.room_count}>
            <Picker label="Otel tipi" help="Rakipleriniz buna göre seçilir. Yanlışsa düzeltin." options={rules.hotel_types} value={form.hotel_type ?? null} onChange={set("hotel_type")} />
            <Picker label="En ucuz fiyatınız neyi kapsıyor?" help="Rakip fiyatları bununla aynı koşula çevrilip kıyaslanır." options={rules.boards} value={form.board ?? null} onChange={set("board")} />
            <Picker label="Yıldız" options={STARS} value={form.star_rating || "0"} onChange={set("star_rating")} />
            {field("room_count", "Toplam oda sayısı", "Paketinizi belirler, takvimlerinizle karşılaştırılır.", "number-pad")}
          </More>,
          <More key="gelismis" title="Gelişmiş ayarlar" hint="Varsayılanlar çoğu otel için uygundur" open={advanced}>
            {field("floor_below_p25_pct", "Alt sınır payı (%)", "Öneri, en ucuz çeyrekteki rakiplerin en fazla bu kadar altına iner.")}
            {field("ceiling_margin_pct", "Üst sınır payı (%)", "Öneri, en pahalı rakiplerin en fazla bu kadar üstüne çıkar. Yüksek sezonda kendiliğinden artar.")}
            {field("tolerance_pct", "“Uygulandı” sayılma payı (±%)", "Fiyatınız öneriye bu kadar yakınsa öneri uygulanmış sayılır.")}
          </More>,
        ]}
      </MoreGroup>
      <Button kind="primary" label="Kaydet" testID="kaydet" busy={busy === "/ayarlar"} onPress={save} />
      {rules.average ? (
        <MoreGroup>
          {[
            <More key="ortalama" title="Ortalama doluluk" hint={rules.average.text}>
              <T tone="ink2">Son 30 gecede ortalama kaç odanızın dolu olduğunu yazın. Yaklaşık bir sayı yeter; ayda bir yenileyin. Oteliniz yarı boşken zam önerileri küçülür.</T>
              {rules.average.total ? (
                <AverageRooms total={rules.average.total} now={String(rules.average.rooms ?? "")} busy={busy === "/doluluk"} onSave={(rooms) => void act({ path: "/doluluk", body: { rooms } })} />
              ) : <T>Önce toplam oda sayınızı kaydedin.</T>}
            </More>,
          ]}
        </MoreGroup>
      ) : null}
      <Button kind="quiet" label="Doluluk takvimleri" icon="calendar" onPress={() => router.push("/calendars")} />
    </>
  );
}

const styles = StyleSheet.create({
  two: { flexDirection: "row", flexWrap: "wrap", gap: 12 },
  half: { flexGrow: 1, flexBasis: 140 },
  options: { gap: 10 },
  option: { flexDirection: "row", gap: 12, borderRadius: 8, alignItems: "center" },
  radio: { width: 22, height: 22, borderRadius: 11, borderWidth: 2, alignItems: "center", justifyContent: "center" },
  dot: { width: 12, height: 12, borderRadius: 6 },
  grow: { flex: 1 },
});
