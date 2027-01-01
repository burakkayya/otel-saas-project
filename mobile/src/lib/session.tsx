import * as SecureStore from "expo-secure-store";
import { createContext, use, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import { request, setToken, whenSessionEnds } from "./api";
import * as cache from "./cache";
import * as reminder from "./reminder";
import type { State } from "./types";

type Phase = "loading" | "out" | "in";
type SignedIn = State & { token: string };
type Session = {
  phase: Phase;
  state: State | null;
  notice: string | null; // giriş ekranında gösterilecek neden: "oturumunuz sona erdi" gibi
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  close: (notice: string | null) => Promise<void>; // çıkış ya da hesap silme: hatırlatma da kapanır
  setState: (state: State) => void;
};

const KEY = "oturum";
const Context = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [phase, setPhase] = useState<Phase>("loading");
  const [state, setStateNow] = useState<State | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const setState = useCallback((next: State) => {
    setStateNow(next);
    cache.save("durum", next);
  }, []);

  const end = useCallback(async (why: string | null) => {
    setToken(null);
    cache.clear();
    setStateNow(null);
    setNotice(why);
    setPhase("out");
    await SecureStore.deleteItemAsync(KEY).catch(() => {});
  }, []);
  const close = useCallback(async (why: string | null) => {
    await Promise.allSettled([end(why), reminder.turnOff()]);
  }, [end]);

  useEffect(() => {
    whenSessionEnds(() => void end("Oturumunuz sona erdi. Lütfen yeniden giriş yapın."));
    // iPhone, silinen uygulamanın anahtarını saklar: yeniden kurulan uygulama eski oturumla açılmaz
    const fresh = cache.firstRun() ? Promise.allSettled([SecureStore.deleteItemAsync(KEY), reminder.forget()]) : Promise.resolve();
    fresh.then(() => SecureStore.getItemAsync(KEY))
      .catch(() => null) // yedekten dönen telefonda anahtar okunamayabilir: yeniden giriş istenir
      .then((saved) => {
        if (saved) {
          setToken(saved);
          setStateNow(cache.load<State>("durum")?.data ?? null);
        }
        setPhase(saved ? "in" : "out");
      });
  }, [end]);

  const signIn = useCallback(async (email: string, password: string) => {
    const { token, ...next } = await request<SignedIn>("/giris", { body: { email, password } });
    cache.clear();
    await SecureStore.setItemAsync(KEY, token, { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY });
    setToken(token);
    setState(next);
    setNotice(null);
    setPhase("in");
  }, [setState]);

  const signOut = useCallback(async () => {
    // İnternet yoksa da çıkılır; sunucudaki oturum o zaman 30 gün sonra kendiliğinden düşer
    await request("/cikis", { method: "POST" }).catch(() => {});
    await close(null);
  }, [close]);

  const value = useMemo(() => ({ phase, state, notice, signIn, signOut, close, setState }), [phase, state, notice, signIn, signOut, close, setState]);
  return <Context value={value}>{children}</Context>;
}

export function useSession(): Session {
  const session = use(Context);
  if (!session) throw new Error("SessionProvider eksik");
  return session;
}
