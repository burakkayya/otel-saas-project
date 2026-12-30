import type { Results as ResultsData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Badge } from "@/ui/Badge";
import { Blocks } from "@/ui/Blocks";
import { Menu } from "@/ui/Menu";
import { Panel, Sections } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

export default function Results() {
  const results = useData<ResultsData>("/etki");
  return (
    <Screen from={results} testID="sonuclar">
      {(d) => (
        <>
          <Panel>
            <T variant="title">{d.answer}</T>
            {d.badge ? <Badge {...d.badge} /> : null}
            <Blocks items={d.blocks} />
          </Panel>
          <T variant="small" tone="muted">{d.note}</T>
          <Sections items={d.sections} />
          <Menu items={[
            { title: "Geçmiş testi", sub: "Öneriler geçmişte ne kadar isabetliydi?", icon: "flask", to: "/backtest" },
            { title: "Raporlar", sub: "Tablo dosyası olarak alın", icon: "file", to: "/reports", testID: "raporlara-git" },
          ]} />
        </>
      )}
    </Screen>
  );
}
