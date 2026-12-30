import assert from "node:assert/strict";
import { test } from "node:test";

import { bandPath, linePath, ticks } from "../../src/lib/chart.ts";

test("eksen yuvarlak sayılarla veriyi kapsar", () => {
  for (const [a, b] of [[31.5, 154], [0, 100], [0, 89], [0.61, 1.42], [80, 80], [0, 0], [1200, 3400], [77.2, 79.9]] as const) {
    const t = ticks(a, b);
    assert.ok(t.length >= 2 && t.length <= 6, `${a}–${b}: ${t}`);
    assert.ok(t[0]! <= a && t[t.length - 1]! >= b, `${a}–${b}: ${t}`);
  }
  assert.deepEqual(ticks(0, 100), [0, 25, 50, 75, 100]);
  assert.deepEqual(ticks(NaN, NaN), [0, 1]);
});

test("verisi olmayan günde çizgi kopar", () => {
  const same = (v: number) => v;
  assert.equal(linePath([1, 2, null, 4], same, same), "M0.0 1.0L1.0 2.0M3.0 4.0h0.01");
  assert.equal(linePath([null, null], same, same), "");
  assert.equal(bandPath([1, 1, null, 1], [2, 2, null, 2], same, same), "M0.0 2.0L1.0 2.0L1.0 1.0L0.0 1.0Z");
});
