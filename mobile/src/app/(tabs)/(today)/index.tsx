import { router, Stack } from "expo-router";
import { useEffect, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import { useAct } from "@/lib/act";
import { useSession } from "@/lib/session";
import { useTheme } from "@/lib/theme";
import type { Night, Today as TodayData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { AverageRooms } from "@/ui/AverageRooms";
import { Button } from "@/ui/Button";
import { Chips } from "@/ui/Choice";
import { Facade, FacadeKey } from "@/ui/Facade";
import { Icon } from "@/ui/Icon";
import { NightRow } from "@/ui/NightRow";
import { Line, Panel, Sections } from "@/ui/Panel";
import { Empty, Screen, Strip } from "@/ui/Screen";
import { Sum } from "@/ui/Sum";
import { T } from "@/ui/Type";

export default function Today() {
  const today = useData<TodayData>("/bugun");
  const { setState } = useSession();
  const fresh = today.data?.state;
  useEffect(() => { if (fresh) setState(fresh); }, [fresh, setState]);
  return (
    <>
      <Stack.Screen options={{ headerRight: () => <Bell /> }} />
      <Screen from={today} testID="bugun">{(d) => <Body data={d} />}</Screen>
    </>
  );
}

function Bell() {
  const theme = useTheme();
  const unread = useSession().state?.unread ?? 0;
  return (
    <Pressable testID="bildirimler" accessibilityRole="button" accessibilityLabel={unread ? `Bildirimler, ${unread} okunmamış` : "Bildirimler"} onPress={() => router.push("/notifications")} hitSlop={6} style={styles.bell}>
      <Icon name="bell" size={24} color={theme.brand} />
      {unread ? <View style={[styles.dot, { backgroundColor: theme.cta, borderColor: theme.bg }]} /> : null}
    </Pressable>
  );
}

function Body({ data }: { data: TodayData }) {
  const { act, busy } = useAct();
  const [room, setRoom] = useState(0);
  const [index, setIndex] = useState(0);
  const now = data.rooms[Math.min(room, data.rooms.length - 1)];
  const night = now?.nights[Math.min(index, now.nights.length - 1)];
  return (
    <>
      {data.setup ? (
        <Strip icon="info" text="Kurulumunuz neredeyse tamam.">
          <Button kind="quiet" label="Rakiplerinizi ve fiyat kurallarınızı gözden geçirin" onPress={() => router.push("/setup")} style={styles.inline} />
        </Strip>
      ) : null}
      {now && night ? (
        <>
          <T variant="title" accessibilityLiveRegion="polite">{now.title}</T>
          {data.rooms.length > 1 ? (
            <Chips label="Oda tipi seçin" options={data.rooms.map((r, i) => ({ id: String(i), name: r.name }))} value={String(room)} onChange={(id) => setRoom(Number(id))} />
          ) : null}
          <Facade room={now.name} nights={now.nights} selected={index} onSelect={setIndex} />
          <Answer night={night} />
          <FacadeKey closed={now.nights.some((n) => n.look === "shut")} />
        </>
      ) : (
        <Panel>
          <Empty title="Bugün için öneri yok" text="Rakip setiniz hazır olduğunda ilk öneriler oluşturulur.">
            <Button label="Rakip setine git" onPress={() => router.push("/rivals")} />
          </Empty>
        </Panel>
      )}
      {data.ask_rooms ? (
        <Panel>
          <T variant="heading">Son 30 gecede ortalama kaç odanız doluydu?</T>
          <T tone="ink2">Yaklaşık bir sayı yeter. Öneriler buna göre zam ya da indirim ister.</T>
          <AverageRooms total={data.ask_rooms.total} busy={!!busy} onSave={(rooms) => void act({ path: "/doluluk", body: { rooms } })} />
        </Panel>
      ) : null}
      <Panel flush>
        <View style={styles.head}>
          <T variant="heading">Önce bunlara bakın</T>
          <T tone="ink2">{data.focus.text}</T>
        </View>
        {data.focus.rows.map((n) => <View key={n.id}><Line /><NightRow night={n} short /></View>)}
        {data.focus.empty ? <Empty icon="check" {...data.focus.empty} /> : null}
        <Line />
        <Button kind="quiet" label="Bütün günleri gör" onPress={() => router.navigate("/prices")} style={styles.all} />
      </Panel>
      <Sections items={data.sections} />
    </>
  );
}

function Answer({ night: n }: { night: Night }) {
  const theme = useTheme();
  return (
    <View style={styles.answer} testID="cevap">
      <View accessible accessibilityLiveRegion="polite" accessibilityLabel={`${n.head}. ${n.price}. ${n.now}`} style={styles.price} testID="fiyat">
        <T variant="hero" numeric>{n.price}</T>
        <T tone="muted">{n.now}</T>
      </View>
      <T variant="heading" testID="baslik">{n.head}</T>
      {n.why ? <T tone="ink2">{n.why}.</T> : null}
      <Button kind="primary" label="Gerekçeyi incele" testID="gerekce" onPress={() => router.push({ pathname: "/suggestion/[id]", params: { id: String(n.id) } })} />
      <View style={styles.state}>
        <View style={styles.item}><Icon name="shield" size={18} color={theme.muted} /><T variant="small" tone="ink2">{n.confidence}</T></View>
        <View style={styles.item}><Icon name="activity" size={18} color={theme.muted} /><T variant="small" tone="ink2">{n.outcome}</T></View>
      </View>
      <Panel><Sum rows={n.sum} /></Panel>
    </View>
  );
}

const styles = StyleSheet.create({
  bell: { width: 44, height: 44, alignItems: "center", justifyContent: "center" },
  dot: { position: "absolute", top: 8, right: 9, width: 11, height: 11, borderRadius: 6, borderWidth: 2 },
  inline: { alignSelf: "flex-start", paddingHorizontal: 0, minHeight: 44 },
  answer: { gap: 12 },
  price: { gap: 0 },
  state: { flexDirection: "row", flexWrap: "wrap", columnGap: 20, rowGap: 6 },
  item: { flexDirection: "row", alignItems: "center", gap: 7 },
  head: { padding: 18, gap: 3 },
  all: { borderRadius: 0, minHeight: 54 },
});
