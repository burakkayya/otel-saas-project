import { useCallback, useState } from "react";
import { Alert, Keyboard } from "react-native";

import { useNotice } from "@/ui/Notice";
import { ApiError, messageOf, request } from "./api";
import type { Done } from "./types";
import { markChanged } from "./useData";

type Send = { path: string; body?: unknown; method?: "POST" | "DELETE"; after?: () => void; leave?: () => void };

/** Sunucuda bir işlem: düğme bekler, görünen ekran yenilenir, sonuç altta yazar. busy: süren işlemin adresi. Reddedilirse null döner.
 * after: yeni veri geldikten sonra · leave: ekrandan çıkaran işlem, yenilemeyi beklemez */
export function useAct() {
  const notice = useNotice();
  const [busy, setBusy] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const act = useCallback(async ({ path, body, method = "POST", after, leave }: Send): Promise<Done | null> => {
    Keyboard.dismiss(); // sonuç yazısı klavyenin altında kalmasın
    setBusy(path);
    setFields({});
    try {
      const done = await request<Done>(path, { method, body });
      const fresh = markChanged();
      if (leave) leave();
      else await fresh;
      after?.();
      notice(done.message, !!done.failed?.length);
      return done;
    } catch (e) {
      if (e instanceof ApiError) setFields(e.fields);
      if (!(e instanceof ApiError && e.kind === "ended")) notice(messageOf(e), true);
      return null;
    } finally {
      setBusy(null);
    }
  }, [notice]);
  return { act, busy, fields };
}

export function confirm(title: string, text: string, action: string, run: () => void): void {
  Alert.alert(title, text, [{ text: "Vazgeç", style: "cancel" }, { text: action, style: "destructive", onPress: run }], { cancelable: true });
}
