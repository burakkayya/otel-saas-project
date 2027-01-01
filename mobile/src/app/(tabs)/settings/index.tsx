import Constants from "expo-constants";
import { useState } from "react";
import { Linking, StyleSheet, View } from "react-native";

import { confirm } from "@/lib/act";
import { useSession } from "@/lib/session";
import { Menu, type MenuItem } from "@/ui/Menu";
import { Frame } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Settings() {
  const { state, signOut } = useSession();
  const [leaving, setLeaving] = useState(false);
  const leave = () => {
    setLeaving(true);
    void signOut();
  };
  const support: MenuItem[] = state?.support
    ? [{ title: "Bize ulaşın", sub: state.support, icon: "mail", testID: "bize-ulasin", onPress: () => void Linking.openURL(`mailto:${state.support}`).catch(() => {}) }] : [];
  return (
    <Frame testID="ayarlar">
      {state ? (
        <View style={styles.hotel}>
          <T variant="title">{state.hotel.name}</T>
          <T tone="ink2">{[state.hotel.place, state.hotel.rooms ? `${state.hotel.rooms} oda` : null].filter(Boolean).join(", ")}</T>
          {state.scan ? <T variant="small" tone="muted">Son fiyat taraması: {state.scan}</T> : null}
        </View>
      ) : null}
      <Menu items={[
        { title: "Fiyat kuralları", sub: "Sınırlar, gider, strateji, otel bilgileri", icon: "sliders", to: "/price-rules", testID: "fiyat-kurallari" },
        { title: "Doluluk takvimleri", sub: "Öneriler kendi satışınızdan öğrensin", icon: "calendar", to: "/calendars" },
        { title: "Oda tipleri", sub: "Rakiplerle karşılaştırma basamakları", icon: "bed", to: "/room-types" },
        { title: "Rakiplerim", sub: "Harita, onay, yeni rakip", icon: "users", to: "/rivals" },
      ]} />
      <Menu items={[
        { title: "Günlük hatırlatma", sub: "Bu telefonda, seçtiğiniz saatte", icon: "bell", to: "/reminder", testID: "hatirlatma" },
        { title: "Abonelik", icon: "card", to: "/subscription" },
        { title: "Hesabım", sub: state?.user.email, icon: "user", to: "/account", testID: "hesabim" },
        { title: "Yasal metinler", sub: "Gizlilik, KVKK, kullanım koşulları", icon: "file", to: "/legal" },
        ...support,
      ]} />
      <Menu items={[{ title: leaving ? "Çıkılıyor…" : "Çıkış yap", icon: "logout", bad: true, testID: "cikis",
        onPress: () => { if (!leaving) confirm("Çıkış yapılsın mı?", "Bu telefondaki kayıtlı veriler ve hatırlatma silinir.", "Çıkış yap", leave); } }]} />
      <T variant="small" tone="muted" center>OtelRadar {Constants.expoConfig?.version}</T>
    </Frame>
  );
}

const styles = StyleSheet.create({ hotel: { gap: 2 } });
