import { useColorScheme } from "react-native";

const light = {
  bg: "#eff3f9", surface: "#ffffff", surface2: "#f5f7fb", surface3: "#e6ebf5", ink: "#0d1a38", ink2: "#414e6b", muted: "#55627f", line: "#d5dcea",
  cta: "#ff6f4e", onCta: "#2b0a02", brand: "#1f49bd", up: "#a8330f", down: "#1f49bd",
  good: "#0b6b4f", goodBg: "#dcf5ea", warn: "#865000", warnBg: "#fff0d6", bad: "#b3261e", badBg: "#fde7e5", info: "#1f49bd", infoBg: "#e3ebfc", hot: "#96330f", hotBg: "#ffe6dc",
  "series-1": "#2f5fe0", "series-2": "#dc5230", "series-3": "#0f8f9c", "series-4": "#b97a00",
  heat: ["#e0e9fa", "#b7ccf4", "#8aaeef", "#f2a884", "#ec7a55", "#ad3318"], heatInk: ["#0d1a38", "#0d1a38", "#0d1a38", "#2b0a02", "#2b0a02", "#ffffff"],
  calUp: [236, 122, 85], calDown: [92, 138, 236], calMid: [240, 243, 249], calInk: "#0d1a38",
  wall: "#dfe6f4", edge: "#b9c6e0", frame: "#ffffff", shut: "#2f57c6", shut2: "#1b3a94", iron: "#0a1848", sill: "#9fb0d3", off: "#1a2a63", shade: "#0a1848", shadeOpacity: 0.11,
  plate: "#ffffff", plateInk: "#0a1848", mapInk: "#0d1a38", scrim: "rgba(10,24,72,.45)",
};
type Palette = typeof light;
const dark: Palette = {
  bg: "#0a1027", surface: "#131c3c", surface2: "#19244a", surface3: "#212e58", ink: "#eef3ff", ink2: "#bdc9e8", muted: "#a0aed2", line: "#2a3866",
  cta: "#ff7d5e", onCta: "#2b0a02", brand: "#8fb2ff", up: "#ffb09b", down: "#8fb2ff",
  good: "#5fd3a8", goodBg: "#12352f", warn: "#f5bd68", warnBg: "#3a2c14", bad: "#ff9a90", badBg: "#431d22", info: "#8fb2ff", infoBg: "#1c2f63", hot: "#ffb09b", hotBg: "#43261f",
  "series-1": "#7ea2ff", "series-2": "#ff8b6a", "series-3": "#3fc0cc", "series-4": "#dba23c",
  heat: ["#212e58", "#2b4487", "#3c62c4", "#a0523a", "#d8694a", "#ff9a7d"], heatInk: ["#eef3ff", "#eef3ff", "#ffffff", "#ffffff", "#2b0a02", "#2b0a02"],
  calUp: [201, 88, 58], calDown: [62, 98, 196], calMid: [33, 46, 88], calInk: "#ffffff",
  wall: "#1a2550", edge: "#0d1638", frame: "#b9c6e8", shut: "#29459c", shut2: "#172e72", iron: "#050a20", sill: "#42538a", off: "#0b1335", shade: "#000000", shadeOpacity: 0.25,
  plate: "#0a1027", plateInk: "#eef3ff", mapInk: "#0d1a38", scrim: "rgba(0,0,0,.6)",
};

/** Gökyüzü şeridi ve pencere ışıkları iki temada da aynıdır. */
export const NIGHT = "#0a1848";
export const LAMPS = { "": null, raise: "#ffd98a", hot: "#ff9a5e", lower: "#7fa6ff", shut: null } as const;

export const FONT = { title: "BricolageGrotesque-Bold", text: "InstrumentSans-Regular", semi: "InstrumentSans-SemiBold", bold: "InstrumentSans-Bold" } as const;
export const RADIUS = { s: 5, m: 8, l: 12 } as const;
export const MAX_WIDTH = 720; // tablette satırlar uzamasın

export type Theme = Palette & { dark: boolean };
const themes = { light: { ...light, dark: false }, dark: { ...dark, dark: true } };
export const useTheme = (): Theme => (useColorScheme() === "dark" ? themes.dark : themes.light);

export const seriesColor = (theme: Theme, name: string): string =>
  (theme as unknown as Record<string, string>)[name] ?? theme["series-1"];
