import { Text, type TextProps, type TextStyle } from "react-native";

import { FONT, useTheme } from "@/lib/theme";

const VARIANTS = {
  hero: { fontFamily: FONT.title, fontSize: 48, lineHeight: 54, letterSpacing: -1 },
  title: { fontFamily: FONT.title, fontSize: 26, lineHeight: 32, letterSpacing: -0.4 },
  heading: { fontFamily: FONT.title, fontSize: 20, lineHeight: 26, letterSpacing: -0.2 },
  strong: { fontFamily: FONT.semi, fontSize: 16, lineHeight: 23 },
  body: { fontFamily: FONT.text, fontSize: 16, lineHeight: 23 },
  small: { fontFamily: FONT.text, fontSize: 14, lineHeight: 20 },
  smallStrong: { fontFamily: FONT.semi, fontSize: 14, lineHeight: 20 },
} satisfies Record<string, TextStyle>;

export type Variant = keyof typeof VARIANTS;
type Props = TextProps & { variant?: Variant; tone?: "ink" | "ink2" | "muted" | "brand" | "up" | "down" | "good" | "bad" | "warn"; numeric?: boolean; center?: boolean };

/** Yazı boyutu telefonun ayarını izler; yalnız dev fiyat rakamı ekrana sığsın diye sınırlıdır. */
export function T({ variant = "body", tone = "ink", numeric, center, style, ...rest }: Props) {
  const theme = useTheme();
  const heading = variant === "title" || variant === "heading";
  return (
    <Text
      accessibilityRole={heading ? "header" : undefined}
      maxFontSizeMultiplier={variant === "hero" ? 1.4 : undefined}
      textBreakStrategy={heading ? "balanced" : "simple"}
      {...rest}
      style={[VARIANTS[variant], { color: theme[tone] }, numeric && { fontVariant: ["tabular-nums"] }, center && { textAlign: "center" }, style]}
    />
  );
}
