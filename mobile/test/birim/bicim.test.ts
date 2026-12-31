import assert from "node:assert/strict";
import { test } from "node:test";

import { amount, change, clock, date, eur, num, pct, value, weekIndex, when } from "../../src/lib/format.ts";
import { screenFor } from "../../src/lib/routes.ts";

test("para ve sayı sitedeki gibi yazılır", () => {
  assert.equal(eur(1234.4), "€1.234");
  assert.equal(eur(-1234.6), "−€1.235");
  assert.equal(eur(-0.2), "€0");
  assert.equal(eur(null), "—");
  assert.equal(eur(32.5), "€32,5");
  assert.equal(eur(132.5), "€133");
  assert.equal(amount(47.5), "47,5");
  assert.equal(num(1234567.891, 2), "1.234.567,89");
  assert.equal(num(1.8, 1), "1,8");
});

test("yüzde işareti sayının önündedir", () => {
  assert.equal(pct(12), "%12");
  assert.equal(pct(12.34, 1, true), "+%12,3");
  assert.equal(pct(-5.3, 0, true), "−%5");
  assert.equal(pct(-0.2, 0, true), "%0");
  assert.equal(pct(null), "—");
});

test("fiyat farkı listede ve takvimde aynı yuvarlanır", () => {
  assert.equal(change(-13.5), "−%14");
  assert.equal(change(13.5), "+%14");
  assert.equal(change(-0.4), "aynı");
  assert.equal(change(null), "—");
});

test("tarih her saat diliminde aynı gündür", () => {
  assert.equal(date("2026-12-30"), "30 Ara");
  assert.equal(date("2026-12-30", "day"), "30 Ara Çar");
  assert.equal(date("2026-12-30", "long"), "30 Aralık Çarşamba");
  assert.equal(date("2027-01-01", "month"), "Ocak 2027");
  assert.equal(weekIndex("2026-12-28"), 0);
  assert.equal(weekIndex("2027-01-03"), 6);
});

test("saat ve son veri zamanı", () => {
  assert.equal(clock(9, 5), "09:05");
  const now = new Date(2026, 11, 30, 18, 0).getTime();
  assert.equal(when(new Date(2026, 11, 30, 9, 15).getTime(), now), "bugün 09:15");
  assert.equal(when(new Date(2026, 11, 28, 21, 40).getTime(), now), "28 Ara 21:40");
});

test("grafik değerleri birimine göre okunur", () => {
  assert.equal(value(82.4, "eur"), "€82");
  assert.equal(value(56, "pct"), "%56");
  assert.equal(value(0.914, ""), "0,91");
  assert.equal(value(null, "eur"), "veri yok");
});

test("site adresi uygulamanın ekranına çevrilir, karşılığı yoksa açılmaz", () => {
  assert.equal(screenFor("/panel/oneriler/1234"), "/suggestion/1234");
  assert.equal(screenFor("/panel/oneriler?sadece=onemli"), "/prices");
  assert.equal(screenFor("/panel/ayarlar#takvimler"), "/calendars");
  assert.equal(screenFor("/panel/ayarlar"), "/price-rules");
  assert.equal(screenFor("/panel/"), "/");
  for (const link of ["/fiyatlar", "https://ornek.test/panel", "/kayit", "", null, undefined]) assert.equal(screenFor(link), null);
});
