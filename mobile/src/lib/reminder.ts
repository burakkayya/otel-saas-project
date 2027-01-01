import * as Notifications from "expo-notifications";
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

/** Günlük hatırlatma telefonun kendisinde kurulur; sunucudan bildirim gönderilmez. */
export type Reminder = { on: boolean; hour: number; minute: number };
const KEY = "hatirlatma";
const CHANNEL = "hatirlatma";
export const DEFAULT: Reminder = { on: false, hour: 9, minute: 0 };

Notifications.setNotificationHandler({
  handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
});

export async function read(): Promise<Reminder> {
  try {
    const saved = JSON.parse((await SecureStore.getItemAsync(KEY)) ?? "null") as Reminder | null;
    return saved && Number.isInteger(saved.hour) && Number.isInteger(saved.minute) ? { ...DEFAULT, ...saved } : DEFAULT;
  } catch {
    return DEFAULT;
  }
}

const granted = (p: Notifications.NotificationPermissionsStatus) =>
  p.granted || p.ios?.status === Notifications.IosAuthorizationStatus.PROVISIONAL;

export async function allowed(): Promise<boolean> {
  return granted(await Notifications.getPermissionsAsync());
}

/** İzin yoksa sorar. false: kullanıcı izin vermedi, hatırlatma kurulmadı. */
export async function turnOn(hour: number, minute: number): Promise<boolean> {
  if (Platform.OS === "android") {
    // Android 13+ izin penceresini ancak bir kanal varken gösterir
    await Notifications.setNotificationChannelAsync(CHANNEL, { name: "Günlük hatırlatma", importance: Notifications.AndroidImportance.DEFAULT });
  }
  const now = await Notifications.getPermissionsAsync();
  if (!granted(now) && !granted(await Notifications.requestPermissionsAsync({ ios: { allowAlert: true, allowSound: true, allowBadge: false } }))) return false;
  await Notifications.cancelAllScheduledNotificationsAsync();
  await Notifications.scheduleNotificationAsync({
    content: { title: "Bugünün fiyatları", body: "Hangi gecelerde fiyat değiştirmeniz gerektiğine bakın.", data: { to: "/" } },
    trigger: { type: Notifications.SchedulableTriggerInputTypes.DAILY, hour, minute, channelId: CHANNEL },
  });
  await SecureStore.setItemAsync(KEY, JSON.stringify({ on: true, hour, minute }));
  return true;
}

/** Yeniden kurulan iPhone uygulaması: eski ayar anahtarlıkta kalmıştır, kurulu bildirim yoktur. */
export const forget = () => SecureStore.deleteItemAsync(KEY);

export async function turnOff(): Promise<void> {
  const { hour, minute } = await read();
  await Notifications.cancelAllScheduledNotificationsAsync();
  await SecureStore.setItemAsync(KEY, JSON.stringify({ on: false, hour, minute }));
}
