type Value = number | null | undefined;
type Place = (v: number) => number;

/** Yuvarlak aralıklı 3–5 eksen değeri; ilki en küçük değerin altında, sonuncusu en büyüğün üstünde. */
export function ticks(min: number, max: number): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  const raw = (max - min || Math.abs(max) || 1) / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => Math.ceil(max / s - 1e-9) - Math.floor(min / s + 1e-9) <= 4)! ?? 10 * power;
  const first = Math.floor(min / step + 1e-9), last = Math.max(Math.ceil(max / step - 1e-9), first + 1);
  return Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toPrecision(10)));
}

const p = (n: number) => n.toFixed(1);

/** Verisi olmayan günde çizgi kopar. Tek başına kalan gün nokta olarak görünür. */
export function linePath(data: Value[], x: Place, y: Place): string {
  let path = "", open = false;
  data.forEach((v, i) => {
    if (v == null) { open = false; return; }
    path += `${open ? "L" : "M"}${p(x(i))} ${p(y(v))}`;
    if (!open && data[i + 1] == null) path += "h0.01";
    open = true;
  });
  return path;
}

export function bandPath(low: Value[], high: Value[], x: Place, y: Place): string {
  let path = "", from = -1;
  const close = (end: number) => {
    if (end - from < 1) return;
    const up = [], back = [];
    for (let i = from; i <= end; i++) { up.push(`${p(x(i))} ${p(y(high[i]!))}`); back.unshift(`${p(x(i))} ${p(y(low[i]!))}`); }
    path += `M${up.join("L")}L${back.join("L")}Z`;
  };
  for (let i = 0; i <= low.length; i++) {
    const known = i < low.length && low[i] != null && high[i] != null;
    if (known && from < 0) from = i;
    if (!known && from >= 0) { close(i - 1); from = -1; }
  }
  return path;
}
