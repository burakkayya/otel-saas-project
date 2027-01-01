import { router } from "expo-router";
import { useState } from "react";

import { useAct } from "@/lib/act";
import { useSession } from "@/lib/session";
import { Button } from "@/ui/Button";
import { Field } from "@/ui/Field";
import { Menu } from "@/ui/Menu";
import { More, MoreGroup, Panel } from "@/ui/Panel";
import { Frame } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Account() {
  const { state, setState } = useSession();
  const { act, busy, fields } = useAct();
  const [name, setName] = useState(state?.user.name ?? "");
  const [now, setNow] = useState("");
  const [next, setNext] = useState("");
  const save = () => void act({ path: "/hesap", body: { full_name: name.trim(), current_password: now, new_password: next }, after: () => {
    if (state) setState({ ...state, user: { ...state.user, name: name.trim() } });
    setNow("");
    setNext("");
  } });
  return (
    <Frame testID="hesap">
      {state ? <T tone="ink2">{state.user.email}</T> : null}
      <Panel>
        <Field label="Ad soyad" value={name} onChangeText={setName} error={fields.full_name} autoComplete="name" textContentType="name" testID="ad" />
      </Panel>
      <MoreGroup>
        {[
          <More key="parola" title="Parolayı değiştir" open={!!(fields.current_password || fields.new_password)}>
            <Field label="Mevcut parola" secret value={now} onChangeText={setNow} error={fields.current_password} autoCapitalize="none" autoCorrect={false} autoComplete="current-password" textContentType="password" />
            <Field label="Yeni parola" secret value={next} onChangeText={setNext} error={fields.new_password} help="En az 8 karakter; en az bir harf ve bir rakam." autoCapitalize="none" autoCorrect={false} autoComplete="new-password" textContentType="newPassword" />
            <T variant="small" tone="muted">Parola değişince öteki cihazlardaki oturumlar kapanır.</T>
          </More>,
          <More key="veri" title="Verileriniz">
            <T>Ad soyadınız, e-posta adresiniz ve oteliniz için girdikleriniz (fiyat sınırları, oda gideri, oda sayısı, ortalama doluluk, takvim bağlantıları) tutulur. Takvimlerden yalnız dolu geceler okunur. Otelinizin iç sistemlerinden veri almıyoruz.</T>
            <Button kind="quiet" label="KVKK aydınlatma metni" onPress={() => router.push({ pathname: "/legal", params: { metin: "kvkk" } })} />
          </More>,
        ]}
      </MoreGroup>
      <Button kind="primary" label="Kaydet" testID="hesap-kaydet" busy={!!busy} onPress={save} />
      <Menu items={[{ title: "Hesabı sil", sub: "Kalıcı olarak silinir, geri alınamaz", icon: "trash", bad: true, to: "/delete-account", testID: "hesabi-sil" }]} />
    </Frame>
  );
}
