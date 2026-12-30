import { NativeTabs } from "expo-router/native-tabs";

import { useSession } from "@/lib/session";
import { FONT, useTheme } from "@/lib/theme";

/** Sekme çubuğu telefonun kendi bileşenidir (UITabBarController, Material NavigationBar). */
export default function Tabs() {
  const theme = useTheme();
  const { state } = useSession();
  return (
    <NativeTabs labelVisibilityMode="labeled" backgroundColor={theme.surface} indicatorColor={theme.surface3} tintColor={theme.brand}
      iconColor={{ default: theme.ink2, selected: theme.brand }}
      labelStyle={{ default: { fontFamily: FONT.semi, fontSize: 11, color: theme.ink2 }, selected: { fontFamily: FONT.semi, fontSize: 11, color: theme.brand } }}>
      <NativeTabs.Trigger name="(today)">
        <NativeTabs.Trigger.Label>Bugün</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf={{ default: "house", selected: "house.fill" }} md="home" />
        {state?.unread ? <NativeTabs.Trigger.Badge>{String(state.unread)}</NativeTabs.Trigger.Badge> : null}
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="prices">
        <NativeTabs.Trigger.Label>Öneriler</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf={{ default: "tag", selected: "tag.fill" }} md="sell" />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="market">
        <NativeTabs.Trigger.Label>Pazar</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf={{ default: "building.2", selected: "building.2.fill" }} md="location_city" />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="results">
        <NativeTabs.Trigger.Label>Sonuçlar</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf={{ default: "chart.bar", selected: "chart.bar.fill" }} md="bar_chart" />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="settings">
        <NativeTabs.Trigger.Label>Ayarlar</NativeTabs.Trigger.Label>
        <NativeTabs.Trigger.Icon sf={{ default: "gearshape", selected: "gearshape.fill" }} md="settings" />
      </NativeTabs.Trigger>
    </NativeTabs>
  );
}
