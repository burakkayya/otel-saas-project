import { FONT, useTheme } from "./theme";

/** Bütün başlık çubukları: sistemin kendi çubuğu, bizim yazı tipimiz. */
export function useHeader() {
  const theme = useTheme();
  return {
    headerTintColor: theme.brand,
    headerTitleStyle: { fontFamily: FONT.semi, fontSize: 17, color: theme.ink },
    headerLargeTitleStyle: { fontFamily: FONT.title, color: theme.ink },
    headerStyle: { backgroundColor: theme.bg },
    headerShadowVisible: false,
    headerBackTitle: "Geri",
    headerTransparent: false,
    contentStyle: { backgroundColor: theme.bg },
  };
}
