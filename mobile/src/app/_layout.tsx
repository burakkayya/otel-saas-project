import * as Notifications from "expo-notifications";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect } from "react";
import { Platform } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { go } from "@/lib/go";
import { useHeader } from "@/lib/screens";
import { SessionProvider, useSession } from "@/lib/session";
import { hideSplash } from "@/lib/splash";
import { NoticeProvider } from "@/ui/Notice";

export default function Root() {
  return (
    <SafeAreaProvider>
      <SessionProvider>
        <NoticeProvider>
          <StatusBar style="auto" />
          <Screens />
        </NoticeProvider>
      </SessionProvider>
    </SafeAreaProvider>
  );
}

function Screens() {
  const { phase } = useSession();
  const header = useHeader();
  useEffect(() => {
    if (phase === "loading") return;
    const timer = setTimeout(hideSplash, 3000); // ilk ekran bunu yerleşince kendisi yapar; bu yalnız emniyet
    return () => clearTimeout(timer);
  }, [phase]);
  useEffect(() => {
    // Günlük hatırlatmaya dokunan kullanıcı Bugün ekranına gelir
    if (phase !== "in") return;
    const sub = Notifications.addNotificationResponseReceivedListener(() => go("/"));
    return () => sub.remove();
  }, [phase]);
  if (phase === "loading") return null;
  return (
    <Stack screenOptions={header}>
      {/* redirectTo ekran adıdır: verilmezse yönlendirici, korumasız ilk ekranı (Yasal metinler) açar */}
      <Stack.Protected guard={phase === "in"} redirectTo="sign-in">
        <Stack.Screen name="(tabs)" options={{ headerShown: false, title: "Bugün" }} />
        <Stack.Screen name="suggestion/[id]" options={{ title: "Öneri" }} />
        <Stack.Screen name="notifications" options={{ title: "Bildirimler" }} />
        <Stack.Screen name="setup" options={{ title: "Kurulum" }} />
        <Stack.Screen name="rivals" options={{ title: "Rakiplerim" }} />
        <Stack.Screen name="demand" options={{ title: "Talep takvimi" }} />
        <Stack.Screen name="backtest" options={{ title: "Geçmiş test" }} />
        <Stack.Screen name="reports" options={{ title: "Raporlar" }} />
        <Stack.Screen name="price-rules" options={{ title: "Fiyat kuralları" }} />
        <Stack.Screen name="calendars" options={{ title: "Doluluk takvimleri" }} />
        <Stack.Screen name="room-types" options={{ title: "Oda tipleri" }} />
        <Stack.Screen name="reminder" options={{ title: "Günlük hatırlatma" }} />
        <Stack.Screen name="subscription" options={{ title: "Abonelik" }} />
        <Stack.Screen name="account" options={{ title: "Hesabım" }} />
        <Stack.Screen name="delete-account" options={{ title: "Hesabı sil" }} />
      </Stack.Protected>
      <Stack.Protected guard={phase === "out"} redirectTo="(tabs)">
        <Stack.Screen name="sign-in" options={{ headerShown: false, title: "Giriş", ...(Platform.OS === "ios" && { statusBarStyle: "light" as const }) }} />
        <Stack.Screen name="forgot" options={{ title: "Parola sıfırlama" }} />
      </Stack.Protected>
      <Stack.Screen name="legal" options={{ title: "Yasal metinler" }} />
    </Stack>
  );
}
