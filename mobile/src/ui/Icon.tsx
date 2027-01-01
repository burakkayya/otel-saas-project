import Svg, { Path } from "react-native-svg";

/** Sitedeki çizimlerin aynısı (partials/ui.html ICONS). */
const PATHS = {
  "activity": "M3 12h4l3-8 4 16 3-8h4",
  "alert": "M12 3l10 18H2zM12 10v4M12 17h.01",
  "arrow-right": "M5 12h14M13 6l6 6-6 6",
  "bed": "M3 19v-9h18v9M3 15h18M7 10V7h5v3",
  "bell": "M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 21h4",
  "building": "M4 21V3h11v18M15 9h5v12M8 7h3M8 11h3M8 15h3M2 21h20",
  "calendar": "M3 5h18v16H3zM3 10h18M8 3v4M16 3v4",
  "card": "M2 5h20v14H2zM2 10h20M6 15h4",
  "chart": "M4 20V10M10 20V4M16 20v-7M22 20H2",
  "check": "M5 12l5 5L20 7",
  "chevron-right": "M9 6l6 6-6 6",
  "coins": "M9 15A6 6 0 1 0 9 3a6 6 0 0 0 0 12M15.5 9.5A6 6 0 1 1 9.5 17",
  "download": "M12 3v12M7 10l5 5 5-5M4 21h16",
  "file": "M6 2h9l5 5v15H6zM14 2v6h6M9 13h6M9 17h6",
  "flask": "M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3M7 15h10",
  "info": "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20M12 16v-5M12 8h.01",
  "logout": "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
  "mail": "M3 5h18v14H3zM3 6l9 7 9-7",
  "pin": "M12 22s7-6 7-12a7 7 0 0 0-14 0c0 6 7 12 7 12M12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5",
  "plus": "M12 5v14M5 12h14",
  "refresh": "M20 11a8 8 0 0 0-14.9-4M4 4v4h4M4 13a8 8 0 0 0 14.9 4M20 20v-4h-4",
  "shield": "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM9 12l2 2 4-4",
  "sliders": "M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4",
  "tag": "M3 12V3h9l9 9-9 9zM7.5 7.5h.01",
  "trash": "M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3",
  "up": "M12 19V5M5 12l7-7 7 7",
  "down": "M12 5v14M19 12l-7 7-7-7",
  "user": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8M4 21a8 8 0 0 1 16 0",
  "users": "M16 20v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 20v-1a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  "x": "M6 6l12 12M18 6L6 18",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 20, color, width = 2 }: { name: string; size?: number; color: string; width?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" accessible={false} importantForAccessibility="no">
      <Path d={PATHS[name as IconName] ?? PATHS.info} stroke={color} strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" fill="none" />
    </Svg>
  );
}
