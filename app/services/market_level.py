"""Bir gece için pazarın otele söylediği fiyat (motorun çıkış noktası).

Her rakibin o geceki fiyatı, otelin o rakibe göre OLAĞAN farkıyla çarpılır (yakın gecelerdeki kendi fiyatı ÷ rakibin
fiyatı, medyan). Böylece ucuz bir rakibin listeden düşmesi "pazar yükseldi", mevsimlik kapanan otel "dolu" sayılmaz;
yalnız rakiplerin kendi alışılmış fiyatlarına göre oynaması fiyatı oynatır.

28 Aralık 2026 gerçek Bodrum fiyatlarında (12 otel, 62 gece) bir otelin fiyatını yalnız rakiplerinden bulma hatası
%8,0'dan %3,6'ya indi (docs/YAPILANLAR.md).
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, timedelta

WINDOW_DAYS = 21       # kıyas, o gecenin ±21 günündeki ortak gecelerden kurulur
MIN_COMMON = 5         # rakiple olağan farkı bilmek için en az ortak gece
GOOD_COMMON = 10       # yakın pencerede bu kadar gece yoksa bütün ortak gecelere bakılır
SOLD_OUT = 3            # dolan rakip en az bu kadarsa gece, kalanların fiyatı oynamasa da güçlüdür
SOLD_OUT_RISE = 0.45    # dolan rakibin tek başına söylediği zam (dolanların payıyla çarpılır): bütün rakipler doluysa sonuç yaklaşık +%35
LONE_RISE = 0.6         # satışta tek rakip kaldıysa onun fiyatı en çok bu kadar zam söyler
EARLY_LOOKS = (1, 2, 3, 5)  # yeni bağlanan otelde bir haftalık geçmiş yoktur; pazarın topluca kayması o zaman bunlardan okunur
LOOKS = (7, 14, 28, 42, 56)  # otelin rakiplere göre yerleşik konumu, bu kadar gün önce görülen fiyatlardan okunur
OLDEST = 3              # eldekilerin en eski üçü: yenilerle kıyaslamak yavaş kayan sezonu gizler
DEAR = 0.5              # otel zaten rakiplerinin bu kadar üstündeyse zammın (altındaysa indirimin) yalnız bir bölümü izlenir
DEAR_SHIFT, DEAR_NIGHT = (1.0, 0.25), (1.25, 0.5)  # kısmanın başladığı konum ve en az izlenen pay: pazarın topluca kaymasında, tek gecenin hareketinde
# Bir haftadan kısa geçmiş yalnız indirimde kullanılır: 60 sanal otelde ilk hafta zammı kâr getirmedi, zarar eden oteli üçe katladı
SETTLED = (5, 26)       # hiç geçmişi olmayan otelin yerleşik konumu: bu kadar gün sonraki, şu an satılan geceler
FAR_NIGHT = 30          # bundan uzak gece onlarla kıyaslanır (sezon açılıyor, otelin fiyatı hep aynı)
LEAD_BAND = 10          # ve yalnız geceye benzer süre kala görülenlerden: son dakika indirimi pazarın kayması sanılmasın
FLAT = 0.06             # otel fiyatını dönemden döneme bundan az oynatmışsa o dönem için ayrıca fiyat vermemiş sayılır
BUSY = 1.4              # pazar otelin alışılmış fiyatının bu katını gösteriyorsa fiyat, misafirin elinde kalan seçeneklere göre sınırlanır
BEST_LEFT = 0.10        # kalan rakiplerin en uygununa yakın: (rakibin fiyatı × bu otelin ona göre olağan farkı) sıralamasında alttan %10
SHRINK = 2             # n rakipte pazar hareketinin n/(n+2)'si izlenir: tek tük rakip fiyatı tek başına sürüklemez
AGREE = (0.6, 0.9)      # rakiplerin bu payından çoğu aynı yönde ve belirgin oynadıysa tek tek oynamaları belirsizlik sayılmaz
CLEAR_MOVE = 0.10       # belirgin hareket
UNKNOWN_NOISE = 0.05   # belirsizlik ölçülemediğinde
MIN_NOISE = 0.015
MOVED_RIVALS, MOVED_NIGHTS = 3, 10  # topluca kayma en az bu kadar rakibin bu kadar ortak gecesinden okunur
MAD = 1.4826             # ortanca mutlak sapmayı standart sapmaya çevirir


@dataclass
class MarketLevel:
    price: float         # otelin o gece için pazara göre fiyatı
    noise: float         # göreli belirsizlik: rakiplerin ayrışması + otelin pazardan olağan sapması
    rivals: int          # hesaba giren rakip
    own_level: float     # otelin bu dönemdeki alışılmış fiyatı
    raw: float = 0.0     # az rakip payı düşülmeden önceki hesap
    low: float = 0.0     # hesapların en düşüğü ve en yükseği: otelin fiyatı bu aralıktaysa yerindedir
    high: float = 0.0
    shift: float = 1.0   # pazarın topluca kaymasının payı; kalanı yalnız bu geceye özgüdür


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


def _weekend(d: date) -> bool:
    return d.weekday() in (4, 5)


def _untouched(own_move: float, market_move: float) -> float:
    """0–1: otel bu dönem (ya da gün türü) için ayrıca fiyat vermemiş mi? Hiç oynatmadıysa 1. Pazarın hareketinin yarısı
    kadar oynattıysa bu bilinçli bir tercihtir (0): otelin kendi farkı korunur."""
    room = max(0.5 * abs(market_move), FLAT) if own_move * market_move >= 0 else FLAT
    return max(0.0, 1 - abs(own_move) / room)


Quotes = list[tuple[float, dict[int, float]]]  # (otelin fiyatı, rakip → fiyatı): bir gecenin aynı anda görülen fiyatları


def _usual(here: Quotes, there: Quotes) -> tuple[dict[int, list[float]], float]:
    """(rakip → otelin `here` gecelerindeki farkları, otelin `there` gecelerini ayrıca fiyatlamamış olma payı)."""
    ratio, moves = {}, []
    if len(here) < MIN_COMMON:
        return ratio, 0.0
    for rid in {j for _, q in here for j in q}:
        a, b = [q[rid] for _, q in here if rid in q], [q[rid] for _, q in there if rid in q]
        if len(a) >= MIN_COMMON:
            ratio[rid] = [own / q[rid] for own, q in here if rid in q]
            if len(b) >= MIN_COMMON:
                moves.append(math.log(statistics.median(b) / statistics.median(a)))
    if len(moves) < 2:
        return ratio, 0.0
    return ratio, _untouched(math.log(statistics.median(p for p, _ in there) / statistics.median(p for p, _ in here)), statistics.median(moves))


Seen = dict[int, tuple[dict[date, float], dict[int, dict[date, float]]]]  # kaç gün önce → (otelin fiyatları, rakiplerin fiyatları)


def _quotes(own: dict[date, float], rivals: dict[int, dict[date, float]], nights: list[date]) -> Quotes:
    return [(own[d], {j: p[d] for j, p in rivals.items() if d in p}) for d in nights if d in own]


def own_level(own: dict[date, float], night: date) -> float | None:
    """Otelin bu dönemdeki alışılmış fiyatı (gecenin kendisi hariç: yanlış girilmiş bir fiyat kendini doğrulamasın)."""
    near = _nearby(own, night)
    if len(near) < MIN_COMMON:
        near = [d for d in own if d != night]
    return statistics.median(own[d] for d in near) if len(near) >= MIN_COMMON else None


def _follow(place: float, start: float, least: float) -> float:
    """Pazarın hareketinin izlenecek payı: rakiplerinin üstünde fiyatlanan otel pazar pahalanınca aynı oranda pahalanırsa boş kalır
    (benzetim: değerinin %60 üstündeki otel %4,5 kaybediyordu)."""
    return max(least, 1 - max(0.0, place - start) / DEAR)


def market_level(own: dict[date, float], rivals: dict[int, dict[date, float]], night: date,
                 weights: dict[int, float] | None = None, tonight: dict[int, float] | None = None, gone: int = 0,
                 extra: int | None = None, today: date | None = None, seen: Seen | None = None) -> MarketLevel | None:
    """own / rivals: tarih → fiyat (yalnız fiyatlı geceler). tonight: rakiplerin o geceki fiyatı (verilmezse rivals'tan).
    gone: o gece satışta görünmeyen (dolan) rakip sayısı. Dolan rakip veri eksiği değil, zam yönünde kanıttır.
    extra: bunlardan olağandan fazla olanı (verilmezse hepsi); her hafta aynı gün fiyat vermeyen rakip dolmuş sayılmaz.
    today, seen: önceki haftalarda görülen fiyatlar. Rakiplerin hepsi birden kaydığında (sezon, fuar, kur) yakın gecelerle kıyas bunu
    göremez; otel o dönemin fiyatını hiç değiştirmediyse kıyas, geceye benzer süre kala görülen eski fiyatlardan kurulur."""
    level = own_level(own, night)
    if level is None:
        return None
    near = _nearby(own, night)
    around = _quotes(own, rivals, near)
    before: Quotes = []
    for back in sorted(seen or {}, reverse=True)[:OLDEST]:
        mine, theirs = seen[back]
        then = today - timedelta(days=back)
        lead = (night - today).days
        before += _quotes(mine, theirs, [then + timedelta(days=k) for k in range(max(0, lead - LEAD_BAND), lead + LEAD_BAND + 1)])
    if not seen and today and (night - today).days >= FAR_NIGHT:
        before = _quotes(own, rivals, [today + timedelta(days=k) for k in range(SETTLED[0], SETTLED[1] + 1)])
    settled, still = _usual(before, around)
    # Hafta sonunu bilerek ayrı fiyatlayan otelin farkı kendi hafta sonlarından okunur; hiç ayırmamışsa pazarın hafta sonu farkı izlenir
    alike = [d for d in near if _weekend(d) == _weekend(night)]
    kind, plain = _usual(_quotes(own, rivals, alike), _quotes(own, rivals, [d for d in near if _weekend(d) != _weekend(night)]))
    if kind and plain < 1:
        level *= (statistics.median(own[d] for d in alike) / level) ** (1 - plain)
    held: list[tuple[float, float]] = []  # yerleşik konumla hesap
    place: list[float] = []  # otelin bu dönemdeki fiyatı ÷ rakibinki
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
        if rid in kind:
            usual *= (statistics.median(kind[rid]) / usual) ** (1 - plain)
        if rid in settled:
            held.append((price * statistics.median(settled[rid]), (weights or {}).get(rid, 1.0)))
        place.append(statistics.median(ratios))
        implied.append((price * usual, (weights or {}).get(rid, 1.0)))
        if rid in settled and still >= 0.5:  # bu dönemde pazar kaymışsa olağan oynama yerleşik gecelerden okunur
            ratios = settled[rid]
        middle = statistics.median(ratios)
        wobble.append(MAD * statistics.median(abs(r / middle - 1) for r in ratios))
    shift = 1.0  # pazarın topluca kayması: yakın gecelerle kıyasta görünmez
    if len(held) >= 2 and len(implied) >= 2:
        shift = weighted_median(held) / weighted_median(implied)
        here = statistics.median(place)
        if shift > 1 and max(seen or {0: 0}) < LOOKS[0]:
            shift = 1.0
        shift **= still * _follow(here if shift > 1 else 1 / here, *DEAR_SHIFT)
        implied = [(v * shift, w) for v, w in implied]
    n = len(implied)
    extra = gone if extra is None else min(gone, extra)
    if n < 2 and extra < SOLD_OUT:
        return None
    raw = weighted_median(implied) if n else level
    if n == 1:  # tek kalan rakibin fiyatı yarı ağırlıkla: yanlış ya da aşırı olabilir
        raw = level * (1 + min(LONE_RISE, (raw / level - 1) / 2))
    if raw > level * BUSY and n > 1:
        # "Bu para verilir mi": misafir kalan otelleri kıyaslar. Gerçek 31 Aralık: 306 €'luk otel 270 € dedirtiyordu ama yanda 5 yıldızlı otel 180 €'ydu
        worth = sorted(v for v, _ in implied)
        at = (n - 1) * BEST_LEFT
        low = worth[int(at)]
        raw = max(level * BUSY, min(raw, low + (worth[min(int(at) + 1, n - 1)] - low) * (at - int(at))))
    spread = MAD * statistics.median(abs(v / raw - 1) for v, _ in implied) / n ** 0.5 if n > 1 else 2 * UNKNOWN_NOISE
    move = raw / level - 1
    # Oynak fiyatlı şehirde (Beyoğlu) tek rakibin ±%20'si olağandır ama onunun birden pahalanması rastlantı olamaz
    # Dolan rakip de "pahalanıyor" diyen bir oydur: beşi dolup kalan üçü pahalanınca geriye üç fiyat kaldı diye kanıt azalmış olmaz
    full_votes = extra if move > 0 and extra >= SOLD_OUT and n > 1 else 0
    agree = sum((v / level - 1) * move > 0 and abs(v / level - 1) >= abs(move) / 3 for v, _ in implied) + full_votes
    same = agree / (n + full_votes) if n + full_votes >= 4 and abs(move) >= CLEAR_MOVE else 0.0
    unsure = 1 - max(0.0, min(1.0, (same - AGREE[0]) / (AGREE[1] - AGREE[0])))
    noise = (spread ** 2 + unsure * (statistics.median(wobble) if wobble else 0.0) ** 2) ** 0.5
    if move > 0 and place:
        move *= _follow(statistics.median(place), *DEAR_NIGHT)
    full = SOLD_OUT_RISE * extra / (n + extra) if extra >= SOLD_OUT else 0.0  # dolanların kendi başına söylediği zam
    if move > 0 or full:
        price = level * (1 + (n * move + gone * max(move, full)) / (n + gone + SHRINK))
    else:
        price = level * (1 + n / (n + SHRINK) * move)
    ends = [price, raw if (raw - level) * (price - level) > 0 else price, *([weighted_median(held)] if len(held) >= 2 and shift != 1 else [])]
    return MarketLevel(round(price, 2), round(max(MIN_NOISE, noise), 4), n, round(level, 2), round(ends[1], 2), round(min(ends), 2), round(max(ends), 2), round(shift, 4))


def moved(own: dict[date, float], rivals: dict[int, dict[date, float]], seen: Seen) -> float:
    """Rakiplerin AYNI geceler için son haftalarda yaptığı toplu fiyat değişikliği, otelinki düşülmüş (log; 0: kayma yok ya da bilinmiyor).

    Geceleri birbiriyle değil kendi eski fiyatıyla kıyaslar: market_level'daki shift otelin mevsimlik fiyat farkı varken kaymayı göremiyordu.
    seen: kaç gün önce → o gün görülen fiyatlar; art arda bakışlar zincirlenir, çünkü iki ay önce bugünkü gecelerin fiyatı yoktu."""
    looks = [seen[b] for b in sorted(seen, reverse=True)] + [(own, rivals)]
    total = 0.0
    for (mine, theirs), (mine_now, theirs_now) in zip(looks, looks[1:]):
        steps = [m for j, p in theirs_now.items() if (m := _same_nights(theirs.get(j, {}), p)) is not None]
        if len(steps) >= MOVED_RIVALS:
            total += statistics.median(steps) - (_same_nights(mine, mine_now) or 0.0)
    return round(total, 4)


def _same_nights(old: dict[date, float], new: dict[date, float]) -> float | None:
    both = [math.log(p / old[d]) for d, p in new.items() if d in old]
    return statistics.median(both) if len(both) >= MOVED_NIGHTS else None
