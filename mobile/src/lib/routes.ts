/** Bildirim ve metinlerdeki site adresini uygulamanın kendi ekranına çevirir. Karşılığı yoksa null: uygulama siteyi açmaz. */
const SCREENS: Record<string, string> = {
  "/panel": "/",
  "/panel/oneriler": "/prices",
  "/panel/pazar": "/market",
  "/panel/talep": "/demand",
  "/panel/rakipler": "/rivals",
  "/panel/performans": "/results",
  "/panel/gecmis-test": "/backtest",
  "/panel/raporlar": "/reports",
  "/panel/ayarlar": "/price-rules",
  "/panel/ayarlar#takvimler": "/calendars",
  "/panel/oda-tipleri": "/room-types",
  "/panel/abonelik": "/subscription",
  "/panel/hesap": "/account",
  "/panel/bildirimler": "/notifications",
  "/panel/hos-geldiniz": "/setup",
};

export function screenFor(link: string | null | undefined): string | null {
  if (!link) return null;
  const suggestion = /^\/panel\/oneriler\/(\d+)$/.exec(link);
  if (suggestion) return `/suggestion/${suggestion[1]}`;
  const [path, hash] = link.split("#");
  const bare = path!.split("?")[0]!.replace(/\/$/, "");
  return (hash && SCREENS[`${bare}#${hash}`]) || SCREENS[bare] || null;
}
