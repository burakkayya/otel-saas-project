import { useState } from "react";

import { confirm } from "@/lib/act";
import { ApiError, messageOf, request } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { Done } from "@/lib/types";
import { Button } from "@/ui/Button";
import { Field } from "@/ui/Field";
import { Panel } from "@/ui/Panel";
import { Frame } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function DeleteAccount() {
  const { close } = useSession();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    setError(undefined);
    try {
      const { message } = await request<Done>("/hesap/sil", { body: { password } });
      await close(message);
    } catch (e) {
      if (!(e instanceof ApiError && e.kind === "ended")) setError(messageOf(e));
      setBusy(false);
    }
  };
  const ask = () => {
    if (!password) return setError("Onaylamak için parolanızı yazın.");
    confirm("Hesap silinsin mi?", "Bu işlem geri alınamaz.", "Hesabı sil", () => void run());
  };
  return (
    <Frame testID="hesap-sil">
      <T variant="title">Hesabınız kalıcı olarak silinir</T>
      <Panel>
        <T>Ad soyadınız, e-posta adresiniz ve bütün oturumlarınız hemen silinir.</T>
        <T>Otelin başka kullanıcısı yoksa aboneliğiniz sona erer; takvimleriniz, fiyat kurallarınız, önerileriniz ve bildirimleriniz de silinir.</T>
        <T>Fatura kayıtları yasal süreleri boyunca saklanır.</T>
        <T variant="strong">Bu işlem geri alınamaz.</T>
      </Panel>
      <Field label="Parolanız" secret value={password} onChangeText={setPassword} error={error} autoCapitalize="none" autoCorrect={false} autoComplete="current-password" textContentType="password" testID="silme-parolasi" />
      <Button kind="danger" label="Hesabı kalıcı olarak sil" testID="silmeyi-onayla" busy={busy} onPress={ask} />
    </Frame>
  );
}
