import { Directory, File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { useState } from "react";
import { StyleSheet, View } from "react-native";

import { ApiError, messageOf, request } from "@/lib/api";
import type { Reports as ReportsData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Button } from "@/ui/Button";
import { useNotice } from "@/ui/Notice";
import { Panel } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Reports() {
  const reports = useData<ReportsData>("/raporlar");
  const notice = useNotice();
  const [busy, setBusy] = useState<string | null>(null);

  const share = async (name: string, title: string) => {
    setBusy(name);
    try {
      const csv = await request<string>(`/raporlar/${name}`, { text: true });
      const folder = new Directory(Paths.cache, "raporlar"); // çıkışta silinir
      folder.create({ intermediates: true, idempotent: true });
      const file = new File(folder, name);
      if (!file.exists) file.create();
      file.write(csv);
      await Sharing.shareAsync(file.uri, { mimeType: "text/csv", UTI: "public.comma-separated-values-text", dialogTitle: title });
    } catch (e) {
      if (!(e instanceof ApiError && e.kind === "ended")) notice(messageOf(e), true);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Screen from={reports} testID="raporlar">
      {(d) => (
        <>
          <T tone="ink2">Dosyayı telefonunuza kaydedin ya da paylaşın. Excel ve Google E-Tablolar açar.</T>
          {d.reports.map((r) => (
            <Panel key={r.title}>
              <View style={styles.text}><T variant="heading">{r.title}</T><T tone="ink2">{r.text}</T></View>
              <View style={styles.files}>
                {r.files.map((f) => (
                  <Button key={f.name} label={f.label} icon="download" accessibilityLabel={`${r.title}, ${f.label}, dosyayı al`} busy={busy === f.name} disabled={!!busy && busy !== f.name} onPress={() => void share(f.name, r.title)} style={styles.file} />
                ))}
              </View>
            </Panel>
          ))}
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  text: { gap: 2 },
  files: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
  file: { flexGrow: 1, minWidth: 104 },
});
