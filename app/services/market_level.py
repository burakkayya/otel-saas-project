"""Bir gece için pazarın otele söylediği fiyat (motorun çıkış noktası).

Her rakibin o geceki fiyatı, otelin o rakibe göre OLAĞAN farkıyla çarpılır (yakın gecelerdeki kendi fiyatı ÷ rakibin
fiyatı, medyan). Böylece ucuz bir rakibin listeden düşmesi "pazar yükseldi", mevsimlik kapanan otel "dolu" sayılmaz;
yalnız rakiplerin kendi alışılmış fiyatlarına göre oynaması fiyatı oynatır.

28 Aralık 2026 gerçek Bodrum fiyatlarında (12 otel, 62 gece) bir otelin fiyatını yalnız rakiplerinden bulma hatası
%8,0'dan %3,6'ya indi (docs/YAPILANLAR.md).
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, timedelta

WINDOW_DAYS = 21       # kıyas, o gecenin ±21 günündeki ortak gecelerden kurulur
MIN_COMMON = 5         # rakiple olağan farkı bilmek için en az ortak gece
GOOD_COMMON = 10       # yakın pencerede bu kadar gece yoksa bütün ortak gecelere bakılır
SOLD_OUT = 3            # fiyatı kalmayan (dolan) rakip en az bu kadarsa ve kıyaslanacak fiyat kalmadıysa gece güçlüdür
SOLD_OUT_RISE = 0.35    # o durumda otelin alışılmış fiyatının üstü: karşılaştırılacak fiyat yoktur, temkinli bir zam
BUSY = 1.4              # pazar otelin alışılmış fiyatının bu katını gösteriyorsa fiyat, misafirin elinde kalan seçeneklere göre sınırlanır
BEST_LEFT = 0.10        # kalan rakiplerin en uygununa yakın: (rakibin fiyatı × bu otelin ona göre olağan farkı) sıralamasında alttan %10
SHRINK = 2             # n rakipte pazar hareketinin n/(n+2)'si izlenir: tek tük rakip fiyatı tek başına sürüklemez
UNKNOWN_NOISE = 0.05   # belirsizlik ölçülemediğinde
MIN_NOISE = 0.015
MAD = 1.4826             # ortanca mutlak sapmayı standart sapmaya çevirir


@dataclass
class MarketLevel:
    price: float         # otelin o gece için pazara göre fiyatı
    noise: float         # göreli belirsizlik: rakiplerin ayrışması + otelin pazardan olağan sapması
    rivals: int          # hesaba giren rakip
    own_level: float     # otelin bu dönemdeki alışılmış fiyatı


def weighted_median(pairs: list[tuple[float, float]]) -> float:
    pairs = sorted(pairs)
    half, acc = sum(w for _, w in pairs) / 2, 0.0
    for i, (v, w) in enumerate(pairs):
        acc += w
        if abs(acc - half) < 1e-9 and i + 1 < len(pairs):
            return (v + pairs[i + 1][0]) / 2
        if acc > half:
            return v
    return pairs[-1][0]


def _nearby(prices: dict[date, float], night: date) -> list[date]:
    around = (night + timedelta(days=k) for k in range(-WINDOW_DAYS, WINDOW_DAYS + 1) if k)
    return [d for d in around if d in prices]


def own_level(own: dict[date, float], night: date) -> float | None:
    """Otelin bu dönemdeki alışılmış fiyatı (gecenin kendisi hariç: yanlış girilmiş bir fiyat kendini doğrulamasın)."""
    near = _nearby(own, night)
    if len(near) < MIN_COMMON:
        near = [d for d in own if d != night]
    return statistics.median(own[d] for d in near) if len(near) >= MIN_COMMON else None


def market_level(own: dict[date, float], rivals: dict[int, dict[date, float]], night: date,
                 weights: dict[int, float] | None = None, tonight: dict[int, float] | None = None, gone: int = 0) -> MarketLevel | None:
    """own / rivals: tarih → fiyat (yalnız fiyatlı geceler). tonight: rakiplerin o geceki fiyatı (verilmezse rivals'tan).
    gone: o gece satışta görünmeyen (dolan) rakip sayısı. Dolan rakip veri eksiği değil, zam yönünde kanıttır."""
    level = own_level(own, night)
    if level is None:
        return None
    near = _nearby(own, night)
    implied: list[tuple[float, float]] = []
    wobble: list[float] = []  # otelin her rakibe göre farkının geceden geceye olağan oynaması
    for rid, prices in rivals.items():
        price = tonight.get(rid) if tonight is not None else prices.get(night)
        if not price:
            continue
        common = [d for d in near if d in prices]
        if len(common) < GOOD_COMMON:
            common = [d for d in own if d != night and d in prices]
        if len(common) < MIN_COMMON:
            continue
        ratios = [own[d] / prices[d] for d in common]
        usual = statistics.median(ratios)
        implied.append((price * usual, (weights or {}).get(rid, 1.0)))
        wobble.append(MAD * statistics.median(abs(r / usual - 1) for r in ratios))
    if len(implied) < 2:
        if gone < SOLD_OUT:
            return None
        rise = max([SOLD_OUT_RISE, *((v / level - 1) / 2 for v, _ in implied)])  # tek kalan rakibin fiyatı yarı ağırlıkla
        return MarketLevel(round(level * (1 + rise), 2), 2 * UNKNOWN_NOISE, len(implied), round(level, 2))
    n = len(implied)
    raw = weighted_median(implied)
    if raw > level * BUSY:
        # "Bu para verilir mi": misafir kalan otelleri kıyaslar. Gerçek 31 Aralık: 306 €'luk otel 270 € dedirtiyordu ama yanda 5 yıldızlı otel 180 €'ydu
        worth = sorted(v for v, _ in implied)
        at = (n - 1) * BEST_LEFT
        low = worth[int(at)]
        raw = max(level * BUSY, min(raw, low + (worth[min(int(at) + 1, n - 1)] - low) * (at - int(at))))
    spread = MAD * statistics.median(abs(v / raw - 1) for v, _ in implied) / n ** 0.5
    noise = (spread ** 2 + statistics.median(wobble) ** 2) ** 0.5
    known = n + gone if raw > level else n
    price = level * (1 + known / (known + SHRINK) * (raw / level - 1))
    return MarketLevel(round(price, 2), round(max(MIN_NOISE, noise), 4), n, round(level, 2))
