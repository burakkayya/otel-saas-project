import * as SplashScreen from "expo-splash-screen";

/** Açılış görseli ilk ekranın içeriği yerleşene kadar durur: arada boş beyaz ekran görünmez. */
void SplashScreen.preventAutoHideAsync();
SplashScreen.setOptions({ fade: true, duration: 250 });

let hidden = false;
export function hideSplash(): void {
  if (hidden) return;
  hidden = true;
  SplashScreen.hide();
}
