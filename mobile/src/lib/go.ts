import { router } from "expo-router";

const TABS = ["/", "/prices", "/market", "/results", "/settings"];

/** Sekmeye giden bağlantı var olan sekmeye döner; öteki ekranlar üste açılır, geri tuşu buraya getirir. */
export const go = (to: string) => (TABS.includes(to) ? router.dismissTo(to as never) : router.navigate(to as never));
