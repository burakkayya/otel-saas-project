import { useCallback, useState } from "react";
import { Alert } from "react-native";

import { useNotice } from "@/ui/Notice";
import { ApiError, messageOf, request } from "./api";
import type { Done } from "./types";
import { markChanged } from "./useData";

type Send = { path: string; body?: unknown; method?: "POST" | "DELETE"; after?: () => void | Promise<void> };

/** Sunucuda bir işlem: düğme bekler, sonuç altta yazar, ekranlar yenilenir. busy: süren işlemin adresi. */
export function useAct() {
  const notice = useNotice();
  const [busy, setBusy] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const act = useCallback(async ({ path, body, method = "POST", after }: Send): Promise<boolean> => {
    setBusy(path);
    setFields({});
    try {
      const { message } = await request<Done>(path, { method, body });
      markChanged();
      await after?.();
      notice(message);
      return true;
    } catch (e) {
      if (e instanceof ApiError) setFields(e.fields);
      if (!(e instanceof ApiError && e.kind === "ended")) notice(messageOf(e), true);
      return false;
    } finally {
      setBusy(null);
    }
  }, [notice]);
  return { act, busy, fields };
}

export function confirm(title: string, text: string, action: string, run: () => void): void {
  Alert.alert(title, text, [{ text: "Vazgeç", style: "cancel" }, { text: action, style: "destructive", onPress: run }], { cancelable: true });
}
