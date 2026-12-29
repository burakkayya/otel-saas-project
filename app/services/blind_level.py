"""Takvimi bağlı olmayan otelin fiyat düzeyi doğru mu? Doluluğu görmeden, iki dolaylı işaretten okunur:

1. Google'da kendisi ne sıklıkta satışta görünmüyor. Sık sık dolan otel ucuzdur; hiç dolmayan otele zam kazandırmaz.
   180 sanal otelde (docs/YAPILANLAR.md §33): gecelerinin dörtte birinden çoğu dolanlarda %8 zam 22 otelin 20'sinde kazandırdı,
   hiç dolmayanlarda dört otelden üçüne kaybettirdi.
2. Yıldızı, misafir puanı ve yorum sayısı aynı olan oteller kaça satıyor. Kaba bir ölçüdür (gerçek Beyoğlu'nda 54 otelde hata %33),
   bu yüzden tek başına fiyat değiştirmez; yalnız hiç dolmayan otelde "pahalı" kanaatini doğrular.
3. Otelci yazdıysa son 30 gecenin ortalama doluluğu. Kesin olması gerekmez. Otel yarı boşsa zammın yarısı istenir: aynı 48 otelde
   en kötü sonuç −%7,4'ten −%2,5'e indi. (Gece gece girilen sayılarla takvimdeki gibi talep modeli kurmak denendi, üç otelden birine kaybettirdi.)
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import date, timedelta

WINDOW = 35            # son bu kadar gecenin doluluğuna bakılır
MIN_NIGHTS = 21        # bundan az gece görülmüşse konuşulmaz
USUAL_FULL = 0.20      # gecelerinin bu kadarı dolan otelin düzeyi doğru sayılır
PRIOR_NIGHTS = 10      # az gecede oran olağana çekilir
SURE_WEEKDAY = 0.8      # haftanın bir günü hep satışa kapalıysa (en az kalış şartı) o gün sayılmaz
RISE, MAX_RISE = 0.60, 0.15
NEVER_FULL = 0.04      # bu payın altı: neredeyse hiç dolmuyor
DEAR_GAP = 0.20        # ve benzer puanlı otellerden bu kadar pahalıysa (log) düzey indirilir
FALL, MAX_FALL = 0.80, 0.25
EMPTY = 0.55           # otelci ortalama doluluğunu yazdıysa: bunun altında boşluk kesindir
EMPTY_GAP = 0.10       # o zaman daha küçük fark da indirim nedenidir
EMPTY_RISE = 0.5       # ve zammın bu kadarı istenir
QUIET_RISE = 0.25      # hiç dolmadığı görülen otelde zammın istenen payı
RISE_FROM = 0.12       # gecelerinin bu kadarı dolan otelde zam tam istenir; arası kademeli
MIN_PEERS = 12
RIDGE = 0.3


@dataclass
class BlindLevel:
    factor: float = 1.0        # alışılmış fiyat düzeyine uygulanacak çarpan
    full: int = 0              # son gecelerden kaçında satışta görünmedi
    nights: int = 0
    gap: float | None = None   # benzer puanlı otellere göre fark (0,3 = %30 pahalı)
    filled: float | None = None  # otelcinin yazdığı ortalama doluluk
    rise: float = 1.0          # zammın istenen payı


def judge(full: int, nights: int, gap: float | None = None, moved: float = 1.0, filled: float | None = None) -> BlindLevel:
    """moved: otelin rakiplere göre konumu o gecelerden beri kaç katına çıktı; yapılmış düzeltme ikinci kez istenmez.
    filled: otelcinin yazdığı ortalama doluluk."""
    out = BlindLevel(1.0, full, nights, gap, filled, EMPTY_RISE if filled is not None and filled < EMPTY else 1.0)
    if nights < MIN_NIGHTS:
        return out
    if filled is None:  # otelci sayısını yazdıysa ona bakılır (EMPTY); ikisini birden uygulamak yeni otellerde iyileştirmedi
        out.rise = round(QUIET_RISE + (1 - QUIET_RISE) * min(1.0, full / nights / RISE_FROM), 3)
    share = (full + USUAL_FULL * PRIOR_NIGHTS) / (nights + PRIOR_NIGHTS)
    if share > USUAL_FULL:
        out.factor = max(1.0, (1 + min(MAX_RISE, RISE * (share - USUAL_FULL))) / max(1.0, moved))
    elif gap is not None and (full <= NEVER_FULL * nights if filled is None else filled < EMPTY):
        above = math.log1p(gap) - (DEAR_GAP if filled is None else EMPTY_GAP)
        out.factor = min(1.0, (1 - max(0.0, min(MAX_FALL, FALL * above))) / min(1.0, moved))
    out.factor = round(out.factor, 4)
    return out


def seen_full(prices: dict[date, float | None], today: date) -> tuple[int, int]:
    """(satışta görünmediği gece, bilinen gece): son WINDOW gecenin her birinin geceye en yakın gözleminden."""
    known = {d: p for d, p in prices.items() if 1 <= (today - d).days <= WINDOW}
    shut: set[date] = set()  # üst üste on gece fiyatsız: dolu değil, kapalı
    run: list[date] = []
    for d in [*sorted(known), None]:
        if d is None or known[d] or run and (d - run[-1]).days > 1:
            shut |= set(run) if len(run) >= 10 else set()
            run = []
        if d is not None and not known[d]:
            run.append(d)
    known = {d: p for d, p in known.items() if d not in shut}
    for wd in range(7):
        same = [not p for d, p in known.items() if d.weekday() == wd]
        rest = [not p for d, p in known.items() if d.weekday() != wd]
        if len(same) >= 4 and rest and sum(same) >= SURE_WEEKDAY * len(same) and sum(rest) <= 0.1 * len(rest):
            known = {d: p for d, p in known.items() if d.weekday() != wd}
    return sum(not p for p in known.values()), len(known)


def moved(own: dict[date, float], rivals: dict[int, dict[date, float]], today: date) -> float:
    """Otelin rakiplere göre konumu, sayılan gecelerden önümüzdeki bir aya kaç katına çıktı?"""
    def place(lo: int, hi: int) -> float | None:
        out = []
        for k in range(lo, hi + 1):
            d = today + timedelta(days=k)
            theirs = [p[d] for p in rivals.values() if d in p]
            if own.get(d) and len(theirs) >= 2:
                out.append(own[d] / statistics.median(theirs))
        return statistics.median(out) if len(out) >= 5 else None

    then, now = place(-WINDOW, -1), place(0, 30)
    return now / then if then and now else 1.0


def headline(b: BlindLevel) -> str:
    if b.factor > 1:
        return f"Son {b.nights} gecenin {b.full} tanesinde satışta görünmediniz: sık doluyorsunuz, fiyatınız düşük"
    if b.filled is not None:
        return f"Odalarınızın ortalama %{b.filled * 100:.0f}'i dolu ve puanı size benzeyen otellerden yaklaşık %{(b.gap or 0) * 100:.0f} pahalısınız"
    return f"Son {b.nights} gecede hiç dolmadınız ve puanı size benzeyen otellerden yaklaşık %{(b.gap or 0) * 100:.0f} pahalısınız" if not b.full else (
        f"Son {b.nights} gecenin yalnız {b.full} tanesinde doldunuz ve puanı size benzeyen otellerden yaklaşık %{(b.gap or 0) * 100:.0f} pahalısınız")


def _solve(a: list[list[float]], y: list[float]) -> list[float]:
    n = len(a[0])
    m = [[sum(r[i] * r[j] for r in a) + (RIDGE if i == j and i else 0.0) for j in range(n)] + [sum(r[i] * v for r, v in zip(a, y))] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                k = m[r][i] / m[i][i]
                m[r] = [u - k * w for u, w in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def value_gap(me: dict, peers: list[dict]) -> float | None:
    """Otelin fiyatı, yıldızı, puanı ve yorum sayısı kendisi gibi olan bir otelin beklenen fiyatından ne kadar yüksek?
    me / peers: {"price", "stars", "rating", "votes"}; aynı ilçede en az MIN_PEERS puanlı otel gerekir."""
    known = [p for p in peers if p.get("price") and p.get("rating")]
    if len(known) < MIN_PEERS or not me.get("price") or not me.get("rating"):
        return None
    stars = statistics.median([p["stars"] for p in known if p.get("stars")] or [3])
    rate = statistics.median(p["rating"] for p in known)

    def feats(p: dict) -> list[float]:
        return [1.0, (p.get("stars") or stars) - stars, p["rating"] - rate, math.log10(max(p.get("votes") or 1, 1)) - 2]

    b = _solve([feats(p) for p in known], [math.log(p["price"]) for p in known])
    return round(me["price"] / math.exp(sum(x * w for x, w in zip(feats(me), b))) - 1, 3)
