import { router } from "expo-router";
import { useState } from "react";

import { messageOf, request } from "@/lib/api";
import type { Done } from "@/lib/types";
import { Button } from "@/ui/Button";
import { Field } from "@/ui/Field";
import { Frame, Strip } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Forgot() {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    if (!email.includes("@")) return setError("E-posta adresinizi yazın.");
    setBusy(true);
    setError(null);
    try {
      setSent((await request<Done>("/parola-sifirla", { body: { email: email.trim() } })).message);
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Frame>
      <T variant="title">Parolanızı mı unuttunuz?</T>
      {sent ? (
        <>
          <Strip icon="info" text={sent} />
          <Button label="Girişe dön" onPress={() => router.back()} />
        </>
      ) : (
        <>
          <T tone="ink2">E-posta adresinizi girin, sıfırlama talebinizi iletelim.</T>
          <Field label="E-posta" value={email} onChangeText={setEmail} error={error ?? undefined} autoCapitalize="none" autoCorrect={false} autoComplete="email" textContentType="emailAddress"
            keyboardType="email-address" returnKeyType="send" onSubmitEditing={() => void submit()} />
          <Button kind="primary" label="Sıfırlama talebi gönder" busy={busy} onPress={() => void submit()} />
        </>
      )}
    </Frame>
  );
}
