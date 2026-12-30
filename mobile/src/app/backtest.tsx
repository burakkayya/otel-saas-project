import { useState } from "react";

import type { Backtest as BacktestData } from "@/lib/types";
import { useData } from "@/lib/useData";
import { Blocks } from "@/ui/Blocks";
import { Segments } from "@/ui/Choice";
import { Panel, Sections } from "@/ui/Panel";
import { Screen } from "@/ui/Screen";
import { T } from "@/ui/Type";

const DAYS = ["30", "45", "60"].map((id) => ({ id, name: `Son ${id} gün` }));
const LEADS = ["3", "7", "14"].map((id) => ({ id, name: `${id} gün önceden` }));

export default function Backtest() {
  const [days, setDays] = useState("45");
  const [lead, setLead] = useState("7");
  const test = useData<BacktestData>(`/gecmis-test?gun=${days}&oncul=${lead}`);
  return (
    <Screen from={test} controls={
      <>
        <Segments label="Dönem" options={DAYS} value={days} onChange={setDays} />
        <Segments label="Öneri kaç gün önce verilmiş olsaydı?" options={LEADS} value={lead} onChange={setLead} />
      </>
    }>
      {(d) => (
        <>
          <Panel>
            <T variant="heading">{d.answer}</T>
            <Blocks items={d.blocks} />
          </Panel>
          <T variant="small" tone="muted">{d.note}</T>
          <Sections items={d.sections} />
        </>
      )}
    </Screen>
  );
}
