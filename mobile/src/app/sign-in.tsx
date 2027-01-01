import { router, useIsFocused } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useRef, useState, type ComponentRef } from "react";
import { Image, StyleSheet, useWindowDimensions, View, type TextInput } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { ApiError, messageOf } from "@/lib/api";
import { useSession } from "@/lib/session";
import { NIGHT } from "@/lib/theme";
import { Button } from "@/ui/Button";
import { Field } from "@/ui/Field";
import { Frame, Strip } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function SignIn() {
  const { signIn, notice } = useSession();
  const insets = useSafeAreaInsets();
  const focused = useIsFocused();
  const { width } = useWindowDimensions();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ text: string; offline: boolean } | null>(null);
  const second = useRef<ComponentRef<typeof TextInput>>(null);

  const submit = async () => {
    if (busy) return; // klavyenin "git" tuşuna ikinci kez basılabilir
    if (!email.trim() || !password) return setError({ text: "E-posta adresinizi ve parolanızı yazın.", offline: false });
    setBusy(true);
    setError(null);
    try {
      await signIn(email.trim(), password);
    } catch (e) {
      setError({ text: messageOf(e), offline: e instanceof ApiError && e.kind !== "refused" });
      setBusy(false);
    }
  };

  return (
    <Frame testID="giris" bleed>
      {/* Üstüne açılan açık renkli ekranlarda saat ve pil simgeleri okunur kalsın */}
      <StatusBar style={focused ? "light" : "auto"} />
      <View style={[styles.sky, { width, paddingTop: insets.top + 28 }]}>
        <Image source={require("../../assets/acilis.png")} style={styles.mark} accessible={false} />
        <T variant="title" style={styles.name}>OtelRadar</T>
        <T style={styles.line}>Her gece için doğru oda fiyatı</T>
      </View>
      <View style={styles.form}>
        <T variant="title">Giriş yapın</T>
        {error ? <Strip icon="alert" warn text={error.text} /> : notice ? <Strip icon="info" text={notice} /> : null}
        <Field label="E-posta" testID="eposta" value={email} onChangeText={setEmail} autoCapitalize="none" autoCorrect={false} autoComplete="email" textContentType="username" keyboardType="email-address"
          returnKeyType="next" submitBehavior="submit" onSubmitEditing={() => second.current?.focus()} />
        <Field ref={second} label="Parola" testID="parola" secret value={password} onChangeText={setPassword} autoCapitalize="none" autoCorrect={false} autoComplete="current-password" textContentType="password"
          returnKeyType="go" onSubmitEditing={() => void submit()} />
        <Button kind="primary" label="Giriş yap" testID="giris-yap" busy={busy} onPress={() => void submit()} />
        <Button kind="quiet" label="Parolamı unuttum" disabled={busy} onPress={() => router.push("/forgot")} />
        <T variant="small" tone="muted" center>Uygulama, OtelRadar hesabı olan oteller içindir.</T>
        <Button kind="quiet" label="Gizlilik ve kullanım koşulları" disabled={busy} onPress={() => router.push("/legal")} />
      </View>
    </Frame>
  );
}

const styles = StyleSheet.create({
  sky: { backgroundColor: NIGHT, alignSelf: "center", paddingHorizontal: 16, paddingBottom: 28, alignItems: "center", gap: 6 },
  mark: { width: 84, height: 84, marginBottom: 6 },
  name: { color: "#fff" },
  line: { color: "#c3cfec" },
  form: { width: "100%", maxWidth: 440, alignSelf: "center", gap: 14, paddingTop: 12 },
});
