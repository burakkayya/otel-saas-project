import { useEffect, useState } from "react";
import { AppState, Linking, StyleSheet, Switch, View } from "react-native";

import * as reminder from "@/lib/reminder";
import { useTheme } from "@/lib/theme";
import { Button } from "@/ui/Button";
import { Picker } from "@/ui/Choice";
import { useNotice } from "@/ui/Notice";
import { Panel } from "@/ui/Panel";
import { Frame, Strip } from "@/ui/Screen";
import { T } from "@/ui/Type";

const two = (n: number) => String(n).padStart(2, "0");
const TIMES = Array.from({ length: 48 }, (_, i) => `${two(Math.floor(i / 2))}:${i % 2 ? "30" : "00"}`).map((id) => ({ id, name: id }));

export default function ReminderScreen() {
  const theme = useTheme();
  const notice = useNotice();
  const [now, setNow] = useState<reminder.Reminder | null>(null);
  const [blocked, setBlocked] = useState(false);
  useEffect(() => {
    const look = async () => {
      const [saved, allowed] = await Promise.all([reminder.read(), reminder.allowed()]);
      setNow((was) => (was && !saved.on ? { ...saved, hour: was.hour, minute: was.minute } : saved)); // kapalıyken seçilen saat, izin için ayarlara gidip dönünce kaybolmaz
      setBlocked((was) => !allowed && (was || saved.on));
    };
    void look();
    const sub = AppState.addEventListener("change", (s) => { if (s === "active") void look(); }); // telefon ayarlarından dönünce
    return () => sub.remove();
  }, []);
  if (!now) return <Frame>{null}</Frame>;

  const time = `${two(now.hour)}:${two(now.minute)}`;
  const set = async (on: boolean, at = time) => {
    const [hour, minute] = at.split(":").map(Number) as [number, number];
    try {
      if (!on) {
        await reminder.turnOff();
        setBlocked(false);
        notice("Hatırlatma kapatıldı.");
      } else if (await reminder.turnOn(hour, minute)) {
        setBlocked(false);
        notice(`Her gün ${at} için hatırlatma kuruldu.`);
      } else {
        setBlocked(true);
        return;
      }
      setNow({ on, hour, minute });
    } catch {
      notice("Hatırlatma kurulamadı. Yeniden deneyin.", true);
    }
  };
  return (
    <Frame testID="hatirlatma-ekrani">
      <T tone="ink2">Her gün seçtiğiniz saatte, bugünün fiyatlarına bakmanızı hatırlatır. Hatırlatma yalnız bu telefonda kurulur.</T>
      {blocked ? (
        <Strip icon="alert" warn text="Bu telefonda bildirim izni kapalı. Hatırlatma için telefonun ayarlarından izin verin.">
          <Button kind="quiet" label="Telefon ayarlarını aç" onPress={() => void Linking.openSettings()} style={styles.link} />
        </Strip>
      ) : null}
      <Panel>
        <View style={styles.row}>
          <T variant="strong" style={styles.grow}>Günlük hatırlatma</T>
          <Switch testID="hatirlatma-ac" accessibilityLabel="Günlük hatırlatma" value={now.on} onValueChange={(on) => void set(on)} trackColor={{ true: theme["series-1"], false: theme.muted }} thumbColor="#ffffff" ios_backgroundColor={theme.muted} />
        </View>
        <Picker label="Saat" title="Hatırlatma saati" options={TIMES} value={time} onChange={(at) => {
          if (now.on) void set(true, at);
          else setNow({ ...now, hour: Number(at.slice(0, 2)), minute: Number(at.slice(3)) });
        }} />
      </Panel>
    </Frame>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 48 },
  grow: { flex: 1 },
  link: { alignSelf: "flex-start", paddingHorizontal: 0, minHeight: 44 },
});
