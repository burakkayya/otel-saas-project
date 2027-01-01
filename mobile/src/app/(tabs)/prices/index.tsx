import { useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { StyleSheet, Switch, View } from "react-native";

import { useAct } from "@/lib/act";
import { useTheme } from "@/lib/theme";
import type { Suggestions } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Button } from "@/ui/Button";
import { Chips, Segments } from "@/ui/Choice";
import { NightRow } from "@/ui/NightRow";
import { CALENDAR_PAD, Line, More, MoreGroup, Panel } from "@/ui/Panel";
import { PriceCalendar } from "@/ui/PriceCalendar";
import { Empty, Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

const DAYS = ["14", "30", "60"].map((id) => ({ id, name: `${id} gün` }));

export default function Prices() {
  const theme = useTheme();
  const { kategori } = useLocalSearchParams<{ kategori?: string }>();
  const [category, setCategory] = useState(kategori ?? "");
  const [days, setDays] = useState("30");
  const [view, setView] = useState("liste");
  const [only, setOnly] = useState(false);
  const { act, busy } = useAct();
  const list = useData<Suggestions>(`/oneriler?gun=${days}${category ? `&kategori=${category}` : ""}`);
  return (
    <Screen from={list} testID="oneriler" controls={<Segments label="Dönem" options={DAYS} value={days} onChange={setDays} />}>
      {(d) => {
        const rows = only ? d.rows.filter((n) => n.action === "raise" || n.action === "lower") : d.rows;
        return (
          <>
            <View style={styles.title}>
              <T variant="title">{d.title}</T>
              {d.sub ? <T tone="ink2">{d.sub}</T> : null}
            </View>
            {d.categories.length > 1 ? <Chips label="Oda basamağı" options={d.categories} value={category || d.category || ""} onChange={setCategory} /> : null}
            <Segments label="Görünüm" options={[{ id: "liste", name: "Liste" }, { id: "takvim", name: "Takvim" }]} value={view} onChange={setView} />
            {!d.rows.length ? (
              <Panel><Empty title="Öneri yok" text="Farklı bir oda ya da dönem seçin." /></Panel>
            ) : view === "takvim" ? (
              <Panel style={CALENDAR_PAD}><PriceCalendar rows={d.rows} /></Panel>
            ) : (
              <Panel flush>
                <View style={styles.only}>
                  <T variant="strong" style={styles.grow}>Yalnız değişecek günler</T>
                  <Switch accessibilityLabel="Yalnız değişecek günler" value={only} onValueChange={setOnly} trackColor={{ true: theme["series-1"], false: theme.muted }} thumbColor="#ffffff" ios_backgroundColor={theme.muted} />
                </View>
                {rows.map((n) => <View key={n.id}><Line /><NightRow night={n} /></View>)}
                {rows.length ? null : <Empty icon="check" title="Fiyatlarınız yerinde" text="Bu dönemde değiştirmeniz gereken bir gün yok." />}
              </Panel>
            )}
            <MoreGroup>
              {[
                <More key="nasil" title="Fiyatı nasıl uygularım?"><T>{d.help}</T></More>,
                <More key="yenile" title="Önerileri yeniden hesapla" hint="Ayarlarınızı değiştirdiyseniz">
                  <T tone="ink2">Öneriler her sabah kendiliğinden yenilenir. Beklemek istemezseniz son verilerle şimdi hesaplayın.</T>
                  <Button label="Yeniden hesapla" icon="refresh" busy={!!busy} onPress={() => void act({ path: "/oneriler/yenile" })} />
                </More>,
              ]}
            </MoreGroup>
          </>
        );
      }}
    </Screen>
  );
}

const styles = StyleSheet.create({
  title: { gap: 3 },
  grow: { flex: 1 },
  only: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 56, paddingHorizontal: 18, paddingVertical: 8 },
});
