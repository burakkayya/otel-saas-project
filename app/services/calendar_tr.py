"""Türkiye resmi tatilleri ve okul tatili dönemleri.

NOT: Dini bayram tarihleri (Ramazan/Kurban) Diyanet takvimine göre her yıl değişir.
Aşağıdaki 2026-2027 tarihleri yaklaşık değerlerdir; canlıya almadan önce resmi
takvimle doğrulanmalıdır (bkz. docs/ACIK_KONULAR.md).
"""
from __future__ import annotations

from datetime import date, timedelta


def _span(start: date, days: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(days)]


FIXED = {
    (1, 1): "Yılbaşı",
    (4, 23): "Ulusal Egemenlik ve Çocuk Bayramı",
    (5, 1): "Emek ve Dayanışma Günü",
    (5, 19): "Atatürk'ü Anma, Gençlik ve Spor Bayramı",
    (7, 15): "Demokrasi ve Milli Birlik Günü",
    (8, 30): "Zafer Bayramı",
    (10, 29): "Cumhuriyet Bayramı",
}

# Yaklaşık dini bayramlar (arife dahil değil)
RELIGIOUS: dict[date, str] = {}
for d in _span(date(2025, 3, 30), 3):
    RELIGIOUS[d] = "Ramazan Bayramı"
for d in _span(date(2025, 6, 6), 4):
    RELIGIOUS[d] = "Kurban Bayramı"
for d in _span(date(2026, 3, 20), 3):
    RELIGIOUS[d] = "Ramazan Bayramı"
for d in _span(date(2026, 5, 27), 4):
    RELIGIOUS[d] = "Kurban Bayramı"
for d in _span(date(2027, 3, 9), 3):
    RELIGIOUS[d] = "Ramazan Bayramı"
for d in _span(date(2027, 5, 16), 4):
    RELIGIOUS[d] = "Kurban Bayramı"

# Yaklaşık okul tatilleri (yaz + yarıyıl)
SCHOOL_BREAKS = [
    (date(2025, 6, 28), date(2025, 9, 7)),
    (date(2026, 1, 17), date(2026, 2, 1)),
    (date(2026, 6, 27), date(2026, 9, 6)),
    (date(2027, 1, 23), date(2027, 2, 7)),
    (date(2027, 6, 26), date(2027, 9, 12)),
]


def holiday_name(d: date) -> str | None:
    if (d.month, d.day) in FIXED:
        return FIXED[(d.month, d.day)]
    return RELIGIOUS.get(d)


def is_school_break(d: date) -> bool:
    return any(a <= d <= b for a, b in SCHOOL_BREAKS)


def _off(d: date) -> bool:
    return d.weekday() >= 5 or holiday_name(d) is not None


def _free_run(d: date) -> tuple[int, bool]:
    """d gününü içeren kesintisiz tatil: (gün sayısı, resmi tatil içeriyor mu). İki tatilin arasında kalan tek iş günü
    köprü sayılır ama gün olarak eklenmez."""
    if not _off(d):
        return 0, False
    days = [d]
    for step in (-1, 1):
        x = d + timedelta(days=step)
        while _off(x) or _off(x + timedelta(days=step)):
            if _off(x):
                days.append(x)
            x += timedelta(days=step)
            if len(days) > 20:
                break
    return len(days), any(holiday_name(x) for x in days)


def holiday_score(d: date) -> float:
    """0-100 arası tatil skoru, GECE bazında: ertesi sabah iş günüyse gecenin tatil değeri düşüktür.

    Bayram geceleri, yılbaşı gecesi ve resmi tatille uzayan hafta sonları yüksek puan alır."""
    nxt = d + timedelta(days=1)
    religious = ("Ramazan Bayramı", "Kurban Bayramı")
    if (d.month, d.day) == (12, 31):
        score = 85.0
    elif holiday_name(d) in religious and holiday_name(nxt) in religious:
        score = 75.0
    elif holiday_name(nxt) in religious:  # arife gecesi
        score = 65.0
    else:
        length, official = _free_run(nxt)
        if official:
            score = 20.0 if length == 1 else 30.0 if length == 2 else 45.0 if length == 3 else 55.0
        else:
            score = 15.0 if length else 0.0  # sıradan hafta sonu
        after = nxt + timedelta(days=1)
        if not length and _off(d) and _off(after) and (_free_run(d)[1] or _free_run(after)[1]):
            score = 35.0  # köprü: tek iş günü izinle birleşir
        if (d.month, d.day) in ((12, 30), (1, 1)) or (holiday_name(d) in religious and not length):
            score = max(score, 40.0)
    if is_school_break(d):
        score += 20
    return min(score, 100.0)


def holidays_between(start: date, end: date) -> list[tuple[date, str]]:
    out = []
    d = start
    while d <= end:
        n = holiday_name(d)
        if n:
            out.append((d, n))
        d += timedelta(days=1)
    return out
