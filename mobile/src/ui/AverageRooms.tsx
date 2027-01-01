import { useState } from "react";

import { Button } from "./Button";
import { Field } from "./Field";

/** Takvimi olmayan otel: son 30 gecede ortalama kaç oda doluydu. */
export function AverageRooms({ total, now = "", busy, onSave }: { total: number; now?: string; busy: boolean; onSave: (rooms: string) => void }) {
  const [rooms, setRooms] = useState(now);
  const [error, setError] = useState<string>();
  const save = () => {
    const ok = /^\d+$/.test(rooms.trim()) && Number(rooms) <= total;
    setError(ok ? undefined : `0 ile ${total} arasında bir sayı yazın.`);
    if (ok) onSave(rooms.trim());
  };
  return (
    <>
      <Field label={`Ortalama dolu oda (toplam ${total})`} value={rooms} onChangeText={setRooms} error={error} keyboardType="number-pad" maxLength={4} />
      <Button label="Kaydet" testID="ortalama-kaydet" busy={busy} onPress={save} />
    </>
  );
}
