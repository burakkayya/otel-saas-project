import { Stack } from "expo-router";

import { useHeader } from "@/lib/screens";

export default function Layout() {
  return (
    <Stack screenOptions={useHeader()}>
      <Stack.Screen name="index" options={{ title: "Sonuçlar", headerLargeTitleEnabled: true }} />
    </Stack>
  );
}
