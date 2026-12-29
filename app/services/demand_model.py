"""Otelin kendi satışından öğrenen fiyat düzeyi.

Pazar düzeyi (market_level) otelin rakiplere göre ALIŞILMIŞ konumunu korur; o konumun kendisi yanlışsa göremez.
Burada otelin takvimindeki (iCal) satışa bakılır ve şu üç soru yanıtlanır:

1. Talep:      bu gece kaç oda istenir? Mevsim, hafta sonu ve rakiplerin o geceki fiyatından tahmin edilir, gecenin
               kendi rezervasyonları geldikçe düzelir. Dolu ya da komşusu dolu geçen günler "talep yok" sayılmaz.
2. Duyarlılık: fiyat değişince satış ne kadar değişiyor? Her fiyat değişikliğinden öğrenilir: bir gecenin fiyatı değişince
               rezervasyonun geliş hızı, aynı gecenin önceki hızına göre nasıl değişti? Gece kendisiyle kıyaslandığı için yoğun
               gecenin hem pahalı hem dolu olması yanıltmaz. Bilinmezken otelin bugünkü düzeyi doğru, odaları boş
               kalıyorsa biraz yüksek sayılır; kendi verisi bu ön kabulün yerini alır.
3. Fiyat:      kalan odadan beklenen kazancı (gelir − dolu odanın gideri) en yüksek yapan konum hangisi? Duyarlılığın
               belirsizliği hesaba katılır; otelin kendi fiyatından az kazandırma ihtimali CARE kat ağır basar.

Konum mutlak ölçülür (kendi fiyatı ÷ pazar endeksi). Otel öneriyi uygulayınca konumu hedefe varır ve öneri durur;
artış üst üste binmez. Denenmiş fiyat aralığının dışına bir seferde en çok TRUST kadar çıkılır.
"""
from __future__ import annotations

import hashlib
import math
import statistics
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.services.market_level import MAD, MIN_COMMON, WINDOW_DAYS, weighted_median

COST = 0.20            # dolu odanın değişken gideri (alışılmış fiyatın payı): temizlik, kahvaltı, komisyon
HALF_LIFE = 28         # gün: dört hafta uzaktaki gece yarı ağırlıkla sayılır
MAX_LEAD = 90          # gün: satış eğrisi konaklamaya bu kadar kaladan başlar
HISTORY = 400          # gün: satışa kapalı günler bu kadar geriye izlenir
MIN_EXPOSURE = 0.12    # satışının bu kadarı bile beklenmeyen uzak gece henüz bir şey söylemez
MIN_ROOM_NIGHTS = 25   # bundan az satışla düzey hakkında konuşulmaz
CURVE_PRIOR = 60       # oda-gece: satış takvimi (kaç gün kala) önbilgisinin ağırlığı
LEAD_MEDIAN = 14       # önbilgi: satışların yarısı son iki haftada
NIGHT_SHAPE = 8.0      # geceden geceye talep oynaması (değişim katsayısı ≈ %35)
CONTROL_EVERY = 8      # ilk FIRST_WEEKS hafta: sekiz haftada bir hafta içi ve bir hafta sonu bölümü karşılaştırma için ayrılır
FIRST_WEEKS, LATER = 8, 16  # sonra on altı haftada bir; duyarlılık her fiyat değişikliğinden öğrenildiği için bu geceler yalnız etkiyi ölçer
TRUST = 0.40           # denenmiş fiyat aralığının dışına bir seferde en çok bu kadar çıkılır
LOWEST, HIGHEST = 0.55, 2.0  # otelin kendi düzeyinden en çok bu kadar uzaklaşılır
PROBE = 0.08           # fiyat denemesi: önerinin bu kadar üstü / altı
PROBE_CAP = 1.0        # deneme payı bunun üstüne çıkmaz
PROBE_FULL = 0.5       # duyarlılık bundan iyi bilinince deneme küçülür
LEAD_CUTS = (0, 3, 7, 14, 28, 50)  # konaklamaların geldiği dönemler: en az bu kadar gün kala
LEAD_SD = 1.0          # satışın bu dönemlere dağılımı ile eğri arasındaki farkın önbilgisi (log)
BLOCK_SD = 0.15        # dört haftadan dört haftaya talep farkının önbilgisi (log)
ARRIVAL_PRIOR = (None, (0.0, 0.5), (1.5, 1.5), (2.0, 3.0))  # SHAPE_PRIOR'un geniş hali: pazar pahalıyken gelen talep fiyata tepki sanılmasın
GROUP = 3              # bir günde beklenenin dört katından bu kadar fazla konaklama birden gelirse toplu satıştır: tek karar sayılır
B_DOUBT = 1.1          # hesaplanan belirsizlik, benzetimdeki gerçek hataya bu payla uyuyor
SHAPE_LIFE = 60        # gün: talebin kalıbı (mevsim, hafta sonu) daha uzun geçmişten öğrenilir
SHAPE_PRIOR = (None, (0.0, 0.35), (1.5, 1.0), (2.0, 1.5))  # (ortalama, genişlik): hafta sonu, mevsim, gecenin pazar fiyatı
LOCAL_PRIOR = 20.0     # oda-gece: son haftaların talep düzeyi, kalıptan bu kadar satışla ayrılır
LEVEL_NIGHTS = 60      # otelin genel fiyat düzeyi önümüzdeki bu kadar gecenin ortasıdır
SWING_PRIOR = 15.0     # gece: geceden geceye oynamanın önbilgisinin ağırlığı
PHI = 1.2              # tek gecede satış sayısının rastgele oynaması (Poisson = 1)
B_SD = 0.6             # duyarlılık önbilgisinin genişliği (log)
EMPTY_DOUBT = 0.35     # odaları hep boş kalan otelde duyarlılık önbilgisi bu kadar yükselir: düzeyi büyük olasılıkla yüksektir
CARE = 4.0             # otelin kendi fiyatından az kazandırma ihtimali, kazançtan bu kadar fazla sayılır


@dataclass
class NightSales:
    """Bir gecenin satışı. ratio: satış süresince ortalama konum (kendi fiyatı ÷ pazar endeksi)."""
    night: date
    sold: float
    ratio: float
    path: list[tuple[int, float]] = field(default_factory=list)  # (kalan gün, o gün dolu oda) eskiden yeniye; iptalde azalır
    known_from: int = 999      # satışın hangi kalan günden beri izlendiği; takvim yeni bağlandıysa öncesi bilinmez
    felt: float = 0.0          # misafirin karşılaştığı konum: o geceyi kapsayan konaklamaların ortalama fiyatı


@dataclass
class Bookings:
    """Takvimden okunan bir gece (ratio hesaplanmadan önce)."""
    sold: float
    path: list[tuple[int, float]]
    known_from: int = 999


@dataclass
class DemandFit:
    capacity: float
    anchor: float              # otelin kendi koyduğu fiyatların konumu (kendi fiyatı ÷ pazar endeksi)
    b: float                   # duyarlılık: konum %1 artınca satış yaklaşık %b azalır
    b_sd: float                # belirsizliği (log)
    shape: list[float]         # talebin kalıbı: [düzey, hafta sonu, mevsim, gecenin pazar fiyatı] (log)
    pivot: float               # satışların görüldüğü ortalama konum (anchor = 1); talep burada iyi bilinir
    swing: float               # geceden geceye talep oynaması (gamma biçim katsayısı; büyükse geceler birbirine benzer)
    curve: list[float]         # curve[k]: satışın konaklamaya k gün kala tamamlanan payı
    tried: tuple[float, float]  # denenmiş fiyat aralığı (anchor = 1)
    room_nights: float
    occupancy: float

    @property
    def known(self) -> float:
        """Duyarlılığın ne kadarı önbilgiden değil otelin kendi verisinden geliyor (0–1)."""
        return 1 - min(1.0, self.b_sd / B_SD) ** 2

    def usual(self, features: list[float]) -> float:
        """Otelin kendi fiyatında o gece beklenen toplam talep (oda)."""
        return math.exp(sum(c * f for c, f in zip(self.shape, features)))


def market_index(rivals: dict[int, dict[date, float]], weights: dict[int, float] | None = None) -> dict[date, float]:
    """Gece → rakiplerin tipik fiyatı. Her rakibin kendi düzeyi ayıklanır; listeye pahalı otel girince endeks oynamaz.
    Az rakip okunan gecede tek rakibin oynaması pazar sanılmaz (_steady)."""
    logs = {r: {d: math.log(p) for d, p in v.items() if p and p > 0} for r, v in rivals.items()}
    logs = {r: v for r, v in logs.items() if len(v) >= MIN_COMMON}
    if len(logs) < 2:
        return {}
    w = {r: (weights or {}).get(r, 1.0) for r in logs}
    base = {r: statistics.median(v.values()) for r, v in logs.items()}
    by_day: dict[date, list[int]] = {}
    for r, v in logs.items():
        for d in v:
            by_day.setdefault(d, []).append(r)
    index: dict[date, float] = {}
    for _ in range(3):
        index = {d: weighted_median([(logs[r][d] - base[r], w[r]) for r in rs]) for d, rs in by_day.items()}
        base = {r: statistics.median(p - index[d] for d, p in v.items()) for r, v in logs.items()}
    level = weighted_median([(b, w[r]) for r, b in base.items()])
    index = _steady(index, {d: [logs[r][d] - base[r] - index[d] for r in rs] for d, rs in by_day.items()})
    return {d: math.exp(i + level) for d, i in index.items()}


def _steady(index: dict[date, float], apart: dict[date, list[float]]) -> dict[date, float]:
    """Gecenin pazar düzeyi, okunan rakip sayısı ve rakiplerin ayrışması kadar güvenilirdir. Güvenilmeyen bölüm yakın
    gecelerin (hafta içi / hafta sonu ayrı) düzeyine çekilir; hiç fiyat okunmayan gece de oradan bilinir.
    apart: gece → rakiplerin o geceki pazar düzeyinden sapması."""
    first, last = min(index), max(index)
    usual: dict[date, float] = {}
    for d in (first + timedelta(days=i) for i in range((last - first).days + 1)):
        near = [index[n] for k in range(-10, 11) if k and (n := d + timedelta(days=k)) in index and is_weekend(n) == is_weekend(d)]
        if len(near) >= 3:
            usual[d] = statistics.median(near)
    known = [d for d in index if d in usual]
    pairs = [e for d in known if len(apart[d]) >= 3 for e in apart[d]] or [e for d in known if len(apart[d]) == 2 for e in apart[d]]
    if not pairs or len(known) < 14:
        return {d: i for d, i in index.items() if len(apart[d]) >= 2}
    one = (MAD * statistics.median(abs(e) for e in pairs)) ** 2 * 1.5  # tek rakibin o geceye özgü oynaması (ortanca payı dahil)
    moves = (MAD * statistics.median(abs(index[d] - usual[d]) for d in known)) ** 2
    real = max(0.1 * moves, moves - statistics.fmean(one / len(apart[d]) for d in known))
    out = {}
    for d in usual:
        n = len(apart.get(d, ()))
        out[d] = usual[d] + (real / (real + one / n) * (index[d] - usual[d]) if n else 0.0)
    return {**{d: i for d, i in index.items() if d not in usual and len(apart[d]) >= 2}, **out}


def local_position(own: dict[date, float], index: dict[date, float], night: date) -> float | None:
    """Otelin bu dönemdeki alışılmış konumu (market_level ile aynı pencere)."""
    around = (night + timedelta(days=k) for k in range(-WINDOW_DAYS, WINDOW_DAYS + 1) if k)
    near = [d for d in around if d in own and d in index]
    if len(near) < MIN_COMMON:
        return None
    return statistics.median(own[d] / index[d] for d in near)


def _stay_counts(stays: dict[int, int]) -> dict[int, float]:
    counts = {n: float(c) for n, c in stays.items()}
    for n, c in ((1, 8.0), (2, 6.0), (3, 4.0), (5, 2.0)):  # az kayıt varken olağan süreler
        counts[n] = counts.get(n, 0.0) + c
    return counts


def stay_clump(stays: dict[int, int]) -> float:
    """Bir satılan oda-gecenin ortalama kaç gecelik konaklamaya ait olduğu. Dört gecelik tek rezervasyon dört ayrı satış
    kanıtı değildir; satış sayılarının güvenirliği bu kadar düşer."""
    counts = _stay_counts(stays)
    return sum(n * n * c for n, c in counts.items()) / sum(n * c for n, c in counts.items())


def stay_kernel(stays: dict[int, int]) -> dict[int, float]:
    """Bir geceyi satın alan misafirin ödediği fiyata komşu gecelerin katkısı. stays: konaklama süresi → sayısı.

    Dört gece kalan misafir dört gecenin ortalamasına bakar; ucuz karşılaştırma gecesinin satışı komşu pahalı geceye de
    taşar. Bu hesaba katılmazsa fiyat duyarlılığı olduğundan küçük, artış olduğundan kârlı görünür."""
    counts = _stay_counts(stays)
    longest = min(14, max(counts))
    out = {k: sum(c * (n - abs(k)) / n for n, c in counts.items() if abs(k) < n) for k in range(1 - longest, longest)}
    total = sum(out.values())
    return {k: v / total for k, v in out.items()}


def felt_ratio(ratios: dict[date, float], night: date, kernel: dict[int, float]) -> float:
    acc = total = 0.0
    for k, w in kernel.items():
        r = ratios.get(night + timedelta(days=k))
        if r:
            acc, total = acc + w * r, total + w
    return acc / total if total else ratios[night]


def prior_share(lead: int) -> float:
    """Satışın konaklamaya `lead` gün kala tamamlanan payı (önbilgi)."""
    return 1.0 if lead <= 0 else 1 / (1 + (lead / LEAD_MEDIAN) ** 1.4)


def stay_windows(stays: dict[int, int]) -> list[tuple[int, list[tuple[int, float]]]]:
    """Bir geceyi kapsayan konaklamalar: [(ilk gecenin farkı, [(son gecenin farkı, payı), …])]."""
    counts = {n: c for n, c in _stay_counts(stays).items() if n <= 14}
    total = sum(n * c for n, c in counts.items())
    longest = max(counts)
    return [(-i, [(n - 1 - i, counts[n] / total) for n in sorted(counts) if n > i]) for i in range(longest)]


def full_days(n: NightSales, capacity: float, today: date) -> int:
    """Gecenin dolu olduğu takvim günleri (bit kümesi; bit t: bugünden HISTORY − t gün önce satışa kapalıydı)."""
    steps, mask = sorted(dict(n.path).items(), reverse=True), 0  # aynı günün son durumu
    if n.sold < capacity * 0.97 and all(c < capacity * 0.97 for _, c in steps):
        return 0
    first = HISTORY - (today - n.night).days  # konaklama gününün biti
    for i, (k, rooms) in enumerate(steps):
        if rooms >= capacity * 0.97:
            end = steps[i + 1][0] if i + 1 < len(steps) else 0
            lo, hi = first - (k - 1), first - end  # dolduğu günün ertesinden, yeniden açıldığı güne kadar
            if hi >= max(lo, 0):
                mask |= ((1 << (hi + 1)) - 1) & ~((1 << max(lo, 0)) - 1)
    return mask


def blocked_leads(full: dict[date, int], night: date, windows: list, today: date) -> list[tuple[int, int, float]]:
    """[(ilk kalan gün, son kalan gün, pay)]: bu geceyi kapsayan konaklamaların satışa kapalı kaldığı dönemler. Komşu gece doluysa o geceyi de kapsayan uzun
    konaklama satılamaz; o yüzden boş kalan oda talepsizlik sayılmaz."""
    first = HISTORY - (today - night).days
    recent = ((1 << (first + 1)) - 1) & ~((1 << max(0, first - MAX_LEAD + 1)) - 1)  # satışın sürdüğü son günler
    near = {k: m & recent for k in range(-13, 14) if (m := full.get(night + timedelta(days=k), 0))}
    if not near:
        return []
    masks: dict[int, float] = {}
    for a, ends in windows:
        mask, at = 0, a
        for b, w in ends:
            while at <= b:
                mask |= near.get(at, 0)
                at += 1
            if mask:
                masks[mask] = masks.get(mask, 0.0) + w
    out = []
    for mask, w in masks.items():
        while mask:
            top = mask.bit_length()  # en geç kapalı günden başlayan kesintisiz dönem
            size = top - ((~mask & ((1 << top) - 1)).bit_length())
            out.append((first - top + size, first - top + 1, w))
            mask &= (1 << (top - size)) - 1
    return out


def booking_curve(nights: list[NightSales], blocked: dict[date, list[tuple[int, int, float]]], today: date, max_lead: int = MAX_LEAD) -> list[float]:
    """Sonuçlanmış ve satışa hep açık kalmış gecelerden: kaç gün kala satışın ne kadarı tamamdı."""
    num, den = [0.0] * (max_lead + 1), [0.0] * (max_lead + 1)
    for n in nights:
        if not n.path or n.night >= today or n.sold <= 0:
            continue
        if sum(w * (prior_share(lo) - prior_share(hi + 1)) for hi, lo, w in blocked[n.night]) > 0.1:
            continue
        leads = sorted(dict(n.path).items())  # kalan gün artan
        keys = [k for k, _ in leads]
        for lead in range(min(max_lead, n.known_from) + 1):
            i = bisect_left(keys, lead)
            num[lead] += leads[i][1] if i < len(keys) else 0
            den[lead] += n.sold
    out = [min(1.0, (num[k] + CURVE_PRIOR * prior_share(k)) / (den[k] + CURVE_PRIOR)) for k in range(max_lead + 1)]
    for k in range(1, max_lead + 1):  # kalan gün arttıkça azalmalı
        out[k] = min(out[k], out[k - 1])
    return out


def _share(curve: list[float], lead: int) -> float:
    return curve[max(0, min(len(curve) - 1, lead))]


def _exposure(blocked: list[tuple[int, int, float]], curve: list[float], lead: int, start: int = MAX_LEAD) -> float:
    """Satışın `start` gün kaladan bugüne dek beklenen payı; satışa kapalı geçen günler sayılmaz."""
    whole = _share(curve, lead) - (_share(curve, start) if start < MAX_LEAD else 0.0)
    return whole - sum(w * (_share(curve, max(lo, lead)) - _share(curve, min(hi + 1, start))) for hi, lo, w in blocked
                       if max(lo, lead) <= min(hi, start - 1))


def is_weekend(d: date) -> bool:
    return d.weekday() in (4, 5)


def block_of(d: date) -> tuple[int, bool]:
    """Deneme bloğu: haftanın hafta içi ya da hafta sonu bölümü (pazar–perşembe / cuma–cumartesi)."""
    return d.toordinal() // 7, is_weekend(d)


def group_of(d: date, since: date | None = None) -> tuple[int, int, int]:
    """(kura grubunun ilk haftası, grubun hafta sayısı, haftanın gruptaki sırası). İlk FIRST_WEEKS haftada CONTROL_EVERY
    haftada bir, sonra LATER haftada bir hafta karşılaştırmaya ayrılır: ilk sonuç iki ayda çıksın, sonra kaçan kazanç az olsun."""
    week = block_of(d)[0]
    start = block_of(since)[0] if since else 0
    n = week - start
    if since and n < FIRST_WEEKS:
        size, base = CONTROL_EVERY, start
    else:
        size, base = LATER, start + (FIRST_WEEKS if since else 0)
    k = (week - base) // size
    return base + k * size, size, (week - base) % size


def arm(hotel_key: str, d: date, special: bool = False, since: date | None = None) -> int | None:
    """Gecenin kurası. 0: karşılaştırma gecesi (otel kendi fiyatında kalır), +1 / −1: önerinin biraz üstü / altı denenir,
    None: kuraya girmez (bayram, yılbaşı gibi özel geceler). Kura talepten bağımsız olduğu için satış farkı fiyattan gelir."""
    if special:
        return None
    first, size, at = group_of(d, since)
    h = hashlib.sha256(f"{hotel_key}|{first}|{is_weekend(d)}".encode()).digest()
    order = sorted(range(size), key=lambda w: h[w])
    place = order.index(at)
    return 0 if place == 0 else 1 if (place + h[31]) % 2 else -1


@dataclass
class _Row:
    night: date
    sold: float
    share: float           # satış süresinin görülen payı
    x: float               # misafirin gördüğü konum ÷ otelin kendi konumu − 1
    weight: float
    full: bool
    lead: int
    f: list[float]


def features(index: dict[date, float], nights: list[date]) -> dict[date, list[float]]:
    """Gece → [1, hafta sonu, mevsim, gecenin pazar fiyatı]. Mevsim: rakip fiyatlarının üç haftalık düzeyi. Rakipler
    talebi yüksek gecede pahalanır; otelin talebinin buna ne kadar eşlik ettiği kendi satışından öğrenilir."""
    logs = {d: math.log(v) for d, v in index.items() if v > 0}
    if not logs:
        return {}
    middle, out = statistics.median(logs.values()), {}
    ordered = sorted(logs)
    for d in nights:
        near = [logs[n] for k in range(-10, 11) if (n := d + timedelta(days=k)) in logs]
        if len(near) < 3:
            edge = min(ordered, key=lambda n: abs((n - d).days))
            near = [logs[edge]]
        season = statistics.median(near)
        out[d] = [1.0, 1.0 if is_weekend(d) else 0.0, season - middle, logs[d] - season if d in logs else 0.0]
    return out


def _solve(a: list[list[float]], y: list[float]) -> list[float]:
    n = len(y)
    m = [row[:] + [v] for row, v in zip(a, y)]
    for i in range(n):
        k = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[k] = m[k], m[i]
        for r in range(n):
            if r != i:
                q = m[r][i] / m[i][i]
                m[r] = [u - q * v for u, v in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def _shape(rows: list[_Row], b: float, clump: float, swing: float, start: list[float] | None = None) -> list[float]:
    """Talebin kalıbı: sayım regresyonu; az veri varken önbilgiye yaslanır (SHAPE_PRIOR)."""
    total = sum(r.weight * r.sold for r in rows)
    coef = start or [math.log(max(1e-6, total) / sum(r.weight * r.share * math.exp(-b * r.x) for r in rows)), 0.0, 0.0, 0.0]
    for _ in range(8):
        grad = [0.0 if p is None else (p[0] - c) / p[1] ** 2 for c, p in zip(coef, SHAPE_PRIOR)]
        hess = [[(1 / p[1] ** 2 if p and i == j else 0.0) for j in range(4)] for i, p in enumerate(SHAPE_PRIOR)]
        for r in rows:
            mu = r.share * math.exp(min(12.0, sum(c * f for c, f in zip(coef, r.f)) - b * r.x))
            v = r.weight / (clump + mu / swing)
            for i in range(4):
                if r.f[i]:
                    grad[i] += v * (r.sold - mu) * r.f[i]
                    for j in range(4):
                        hess[i][j] += v * mu * r.f[i] * r.f[j]
        step = _solve(hess, grad)
        coef = [c + max(-1.0, min(1.0, s)) for c, s in zip(coef, step)]
        if max(abs(s) for s in step) < 1e-3:
            break
    return coef


def fair_sensitivity(rows: list[_Row], usual: dict[date, float], capacity: float, swing: float, cost: float) -> float:
    """Otelin kendi fiyat düzeyi doğruysa duyarlılık ne olmalı? Önbilgi budur: aksi görülene dek otelin düzeyine güvenilir.
    Sık dolan otelde doğru düzey daha yüksek olduğundan aynı düzey daha duyarlı misafir demektir. Odaları boş duran otelde
    ise fiyatın yüksek olma ihtimali düşük olmasından fazladır; güven boş kalan pay kadar azalır (EMPTY_DOUBT)."""
    sold = lost = asked = 0.0
    for r in rows:
        m = usual[r.night]
        var = m * PHI + m * m / swing
        sold += r.weight * expected_sales(capacity, m, var)
        lost += r.weight * m * 0.5 * (1 + math.erf((capacity - m) / math.sqrt(2 * var)))
        asked += r.weight * m
    if lost <= 0:
        return 1 / (1 - cost)
    return max(0.8, min(4.0, (1 + EMPTY_DOUBT * lost / asked) * sold / lost / (1 - cost)))


@dataclass
class _Arrival:
    """Bir giriş günü: satışın her fiyat döneminde beklenen payı, misafirin gördüğü konum ve gelen konaklama."""
    night: date
    f: list[float]
    parts: list[tuple[float, float, int, int]]  # (satışın beklenen payı, konum − 1, gelen konaklama, satış dönemi)


def arrival_rows(arrivals: dict[date, dict[int, int]], prices_seen: dict[date, list[tuple[int, float]]], index: dict[date, float], anchor: float,
                 stays: dict[int, int], full: dict[date, int], curve: list[float], feats: dict[date, list[float]], known: dict[date, int],
                 today: date) -> list[_Arrival]:
    """Giriş günlerinin satışı, fiyatın değiştiği günlerden bölünmüş. arrivals: giriş günü → {kaç gün kala ayırtıldığı: konaklama}. Oda-gece değil
    konaklama sayılır: dört gecelik tek karar dört ayrı satış gibi oynamaz."""
    counts = {n: c for n, c in _stay_counts(stays).items() if n <= 14}
    total = sum(counts.values())
    windows = [(0, [(n - 1, counts[n] / total) for n in sorted(counts)])]
    kernel = {k: sum(c / n for n, c in counts.items() if n > k) / total for k in range(max(counts))}
    kernel = {k: w for k, w in kernel.items() if w >= 0.04}
    past = [sum(c.values()) for d, c in arrivals.items() if d < today]
    usual = statistics.median(past) if past else 0.0
    daily = [usual * (_share(curve, k) - _share(curve, k + 1)) for k in range(MAX_LEAD)]  # k gün kala bir günde beklenen konaklama

    def decisions(k: int, n: int) -> int:
        """Kaç ayrı karar: fiyata bakmadan gelen grup on oda kapatınca on misafir fiyatı uygun buldu sanılmasın."""
        here = daily[k] if k < MAX_LEAD else 0.0
        if len(past) < 7:  # takvim yeni bağlandı: olağan satış henüz bilinmiyor
            return n
        return n if n <= GROUP + 4 * here else max(1, round(here))

    steps = {}
    for d, seen in prices_seen.items():
        if d in index and seen:
            kept = [s for i, s in enumerate(seen) if not i or abs(s[1] / seen[i - 1][1] - 1) > 0.002]  # yalnız fiyatın değiştiği günler
            steps[d] = [(d.toordinal() - k, p / index[d] / anchor - 1) for k, p in kept]  # (gün, konum)
    out = []
    for d in feats:
        if d not in steps:
            continue
        at, now = d.toordinal(), min(today.toordinal(), d.toordinal())
        start = at - min(MAX_LEAD, known.get(d, MAX_LEAD))
        if now - start < 1:
            continue
        near = [(w, steps[n]) for k, w in kernel.items() if (n := d + timedelta(days=k)) in steps]
        cuts = sorted({start, now + 1, *(t for _, s in near for t, _ in s[1:] if start < t <= now), *(at - k + 1 for k in LEAD_CUTS[1:] if start < at - k + 1 <= now)})
        closed, sold = blocked_leads(full, d, windows, today), arrivals.get(d, {})
        parts, whole = [], sum(w for w, _ in near)
        for a, b in zip(cuts, cuts[1:]):  # a günü dahil, b günü hariç
            e = _exposure(closed, curve, at - b + 1, at - a + 1) if at - a + 1 < MAX_LEAD else _exposure(closed, curve, at - b + 1)
            n = sum(decisions(k, c) for k, c in sold.items() if a <= at - k < b)
            if e <= 1e-6 and not n:
                continue
            x = sum(w * next((r for t, r in reversed(s) if t <= a), s[0][1]) for w, s in near) / whole
            parts.append((max(e, 1e-6), x, n, max(i for i, k in enumerate(LEAD_CUTS) if at - b + 1 >= k)))
        if parts:
            out.append(_Arrival(d, feats[d], parts))
    return out


def learn_sensitivity(rows: list[_Arrival], b0: float, swing: float = NIGHT_SHAPE) -> tuple[float, float]:
    """(duyarlılık, belirsizliği): satış hızı her fiyat değişince ne kadar değişti?

    Gecenin görünmeyen talebi gamma dağılır ve o gecenin kendi satışından öğrenilir; motorun satışa bakarak verdiği fiyat bu yüzden
    sonucu yanıltmaz. Satışın kaç gün kala geldiği de birlikte öğrenilir: yoksa son günlerde hep inen fiyat eğriyle karışır."""
    blocks = sorted({r.night.toordinal() // 28 for r in rows})
    at = {b: 4 + len(LEAD_CUTS) + i for i, b in enumerate(blocks)}
    size = 5 + len(LEAD_CUTS) + len(blocks)
    sold = sum(n for r in rows for _, _, n, _ in r.parts)
    share = sum(e for r in rows for e, _, _, _ in r.parts)
    coef = [math.log(max(1.0, sold) / share), 0.0, 0.0, 0.0] + [0.0] * (size - 5) + [math.log(b0)]
    prior = [*ARRIVAL_PRIOR, *[(0.0, LEAD_SD)] * len(LEAD_CUTS), *[(0.0, BLOCK_SD)] * len(blocks), (math.log(b0), B_SD)]
    hess = []
    for _ in range(2):
        for _ in range(12):
            grad = [0.0 if p is None else (p[0] - c) / p[1] ** 2 for c, p in zip(coef, prior)]
            hess = [[(1 / p[1] ** 2 if p and i == j else 0.0) for j in range(size)] for i, p in enumerate(prior)]
            b = math.exp(coef[-1])
            for r in rows:
                k = at[r.night.toordinal() // 28]
                u = math.exp(min(12.0, sum(c * f for c, f in zip(coef, r.f)) + coef[k]))
                s0 = s1 = s2 = nx = n = 0.0
                bins: dict[int, list[float]] = {}
                for e, x, c, q in r.parts:
                    m = u * e * math.exp(coef[4 + q] - b * x)
                    s0, s1, s2, n, nx = s0 + m, s1 + m * x, s2 + m * x * x, n + c, nx + c * x
                    g = bins.setdefault(4 + q, [0.0, 0.0, 0.0])
                    g[0], g[1], g[2] = g[0] + m, g[1] + m * x, g[2] + c
                w = (swing + n) / (swing + s0)
                v = w / (swing + s0)
                z = [(i, f) for i, f in enumerate(r.f) if f] + [(k, 1.0)]
                left, cross = n - w * s0, w * s0 - v * s0 * s0
                hx = -b * (w * s1 - v * s0 * s1)
                for i, f in z:
                    grad[i] += f * left
                    hess[i][-1] += f * hx
                    hess[-1][i] += f * hx
                    row = hess[i]
                    for j, g in z:
                        row[j] += f * g * cross
                    for q, (m, _, _) in bins.items():
                        h = f * (w * m - v * s0 * m)
                        row[q] += h
                        hess[q][i] += h
                for q, (m, mx, c) in bins.items():
                    grad[q] += c - w * m
                    h = -b * (w * mx - v * m * s1)
                    hess[q][-1] += h
                    hess[-1][q] += h
                    hess[q][q] += w * m
                    for t, (m2, _, _) in bins.items():
                        hess[q][t] -= v * m * m2
                grad[-1] += -b * (nx - w * s1)
                hess[-1][-1] += b * b * (w * s2 - v * s1 * s1)
            step = _solve(hess, grad)
            coef = [c + max(-0.7, min(0.7, s)) for c, s in zip(coef, step)]
            if max(abs(s) for s in step) < 5e-3:
                break
        b, extra, mass = math.exp(coef[-1]), 0.0, 0.0
        for r in rows:
            u = math.exp(min(12.0, sum(c * f for c, f in zip(coef, r.f)) + coef[at[r.night.toordinal() // 28]]))
            m, n = sum(u * e * math.exp(coef[4 + q] - b * x) for e, x, _, q in r.parts), sum(c for _, _, c, _ in r.parts)
            extra, mass = extra + (n - m) ** 2 - m, mass + m * m
        base = SWING_PRIOR * (sold / len(rows)) ** 2
        swing = 1 / max(0.02, min(0.8, (extra + base / NIGHT_SHAPE) / (mass + base)))
    inverse = _solve(hess, [0.0] * (size - 1) + [1.0])
    return math.exp(coef[-1]), B_DOUBT * math.sqrt(max(1e-4, inverse[-1]))


def fit(nights: list[NightSales], blocked: dict[date, list[tuple[int, int, float]]], curve: list[float], capacity: float, today: date,
        anchor: float, feats: dict[date, list[float]], clump: float = 2.0, cost: float = COST,
        arrivals: list[_Arrival] | None = None) -> DemandFit | None:
    """nights: son haftaların sonuçlanmış geceleri ile satışı süren gelecek geceler.
    anchor: otelin kendi koyduğu fiyatların konumu (öneriler uygulanmadan önceki)."""
    rows = []
    for n in nights:
        lead = max(0, (n.night - today).days)
        share = _exposure(blocked[n.night], curve, lead)
        if share < MIN_EXPOSURE or n.ratio <= 0:
            continue
        rows.append(_Row(n.night, min(n.sold, capacity), share, (n.felt or n.ratio) / anchor - 1,
                         0.5 ** (abs((n.night - today).days) / SHAPE_LIFE), any(hi >= lead for hi, _, _ in blocked[n.night]), lead, feats[n.night]))
    total = sum(r.sold for r in rows)
    if len(rows) < 14 or total < MIN_ROOM_NIGHTS:
        return None
    swing, b, shape = NIGHT_SHAPE, 1 / (1 - cost), None
    for _ in range(2):
        shape = _shape(rows, b, clump, swing, shape)
        b = fair_sensitivity(rows, {r.night: math.exp(sum(c * f for c, f in zip(shape, r.f))) for r in rows}, capacity, swing, cost)
    b, b_sd = learn_sensitivity(arrivals, b) if arrivals else (b, B_SD)
    shape = _shape(rows, b, clump, swing, shape)
    mu = {r.night: r.share * math.exp(sum(c * f for c, f in zip(shape, r.f)) - b * r.x) for r in rows}
    near = {r.night: 0.5 ** (abs((r.night - today).days) / HALF_LIFE) for r in rows}
    # son haftalar kalıptan saptıysa düzey onlara çekilir (talep düştü / arttı)
    k = LOCAL_PRIOR
    shape[0] += math.log((k + sum(near[r.night] * r.sold for r in rows)) / (k + sum(near[r.night] * mu[r.night] for r in rows)))
    # geceden geceye oynama: sayımın kendi oynamasından fazlası
    done = [r for r in rows if not r.full]
    extra = sum(r.weight * ((r.sold - mu[r.night]) ** 2 - PHI * mu[r.night]) for r in done)
    size = sum(r.weight * mu[r.night] ** 2 for r in done)
    base = SWING_PRIOR * (total / len(rows)) ** 2
    swing = 1 / max(0.02, min(0.6, (extra + base / NIGHT_SHAPE) / (size + base)))
    mass = sum(near[r.night] * mu[r.night] for r in rows)
    pivot = 1 + sum(near[r.night] * mu[r.night] * r.x for r in rows) / mass
    proven = sorted((1 + r.x, r.weight) for r in rows if r.share >= 0.5) or [(1.0, 1.0)]
    whole, acc, tried = sum(w for _, w in proven), 0.0, [proven[0][0], proven[-1][0]]
    for x, w in proven:
        if acc < 0.1 * whole <= acc + w:
            tried[0] = x
        if acc < 0.9 * whole <= acc + w:
            tried[1] = x
        acc += w
    past = [r for r in rows if r.lead == 0]
    occ = sum(r.sold for r in past) / (capacity * len(past)) if past else 0.0
    return DemandFit(capacity, anchor, b, b_sd, shape, pivot, swing, curve, (min(tried[0], 1.0), max(tried[1], 1.0)), total, occ)


def expected_sales(rooms: float, mean: float, var: float) -> float:
    """Kalan odayla sınırlı beklenen satış: E[min(oda, talep)] (normal yaklaşım)."""
    if rooms <= 0 or mean <= 0:
        return 0.0
    sd = math.sqrt(var)
    z = (rooms - mean) / sd
    if z > 4:
        return mean
    pdf = math.exp(-z * z / 2) / 2.5066282746
    cdf = 0.5 * (1 + math.erf(z / 1.41421356237))
    return max(0.0, mean - sd * (pdf - z * (1 - cdf)))


@dataclass
class NightAdvice:
    ratio: float          # önerilen konum (kendi fiyatı ÷ pazar endeksi)
    level: float          # otelin olağan gecesi için önerilen konum
    demand: float         # beklenen toplam talep (satılan + gelecek, oda), otelin kendi fiyatında
    expected_occ: float   # öneriyle beklenen doluluk
    probe: float = 0.0    # fiyat denemesi: önerinin üstüne eklenen küçük fark (−0,08 … +0,08)


HERMITE = ((0.0, 0.5333), (1.3556, 0.2221), (-1.3556, 0.2221), (2.8570, 0.0113), (-2.8570, 0.0113))


def advise(f: DemandFit, feats: list[float], lead: int, sold: float, x: float | None, arm_: int | None = None,
           cost: float = COST) -> NightAdvice:
    """x: bu gecenin şimdiye dek satıldığı ortalama konum ÷ otelin kendi konumu − 1."""
    share, usual = _share(f.curve, lead), max(0.3, f.usual(feats))
    seen = usual * share * math.exp(-f.b * (x or 0.0))
    sure = f.swing + seen / PHI                      # gecenin talebi hakkında bilinen
    demand = usual * (f.swing + sold / PHI) / sure
    left, rooms = demand * max(0.02, 1 - share), max(1.0, f.capacity - sold)  # dolu gecede iptal olursa açılacak oda
    lo, hi = max(LOWEST, f.tried[0] * (1 - TRUST)), min(HIGHEST, f.tried[1] * (1 + TRUST))
    at_pivot = left * math.exp(-f.b * (f.pivot - 1))
    bs = [(f.b * math.exp(z * f.b_sd), w) for z, w in HERMITE]

    def gain(i: int) -> float:
        """Kalan odadan beklenen kazanç; duyarlılık kesin bilinmediği için olası değerlerinin ortalaması alınır. Otelin kendi
        fiyatından az kazandırma ihtimali fazladan sayılır: az bilinirken otelin düzeyinden uzaklaşılmaz, öğrenildikçe serbestleşir."""
        total = 0.0
        for (b, w), base in zip(bs, own):
            here = earn(b, points[i])
            total += w * (here - CARE * max(0.0, base - here))
        return total

    def earn(b: float, x: float) -> float:
        m = at_pivot * math.exp(-b * (x - f.pivot))
        return (x - cost) * expected_sales(rooms, m, m * PHI + m * m / sure)

    own = [earn(b, 1.0) for b, _ in bs]  # otelin kendi fiyatıyla
    points = [lo * (hi / lo) ** (i / 32) for i in range(33)]
    near = max(range(0, 33, 4), key=gain)
    best = points[max(range(max(0, near - 3), min(32, near + 3) + 1), key=gain)]
    probe = (arm_ or 0) * PROBE * min(PROBE_CAP, f.b_sd / PROBE_FULL)
    final = sold + expected_sales(rooms, m := at_pivot * math.exp(-f.b * (best - f.pivot)), m * PHI + m * m / sure)
    return NightAdvice(round(best * (1 + probe) * f.anchor, 4), round(best * f.anchor, 4), round(sold + left, 1),
                       round(min(1.0, final / f.capacity), 3), round(probe, 4))


@dataclass
class LevelPlan:
    """Bir gece için: pazarın söylediği fiyata uygulanacak çarpanlar."""
    level: float      # otelin genel fiyat düzeyi (1 = alışılmış düzey doğru)
    scarcity: float   # bu gecenin talebi odalara göre: dolacak gecede 1'in üstünde, sakin gecede altında
    trial: float      # fiyat denemesi: önerinin üstüne eklenen küçük pay (0: deneme yok)
    advice: NightAdvice
    change: float | None = None  # en çok kazandıran fiyat ÷ otelin o geceki fiyatı; kendi fiyatı görülmediyse yok


def average_ratio(seen: list[tuple[int, float]], index: float, curve: list[float], lead: int = 0) -> float | None:
    """Gecenin satış süresindeki ortalama konumu. Her fiyat, bir sonraki
    görülene kadar gelen satış kadar ağırdır; ilk görülmeden önceki satış ilk fiyata yazılır. seen: (kalan gün, fiyat)."""
    if not seen:
        return None
    total = acc = before = 0.0
    for i, (_, p) in enumerate(seen):
        after = _share(curve, seen[i + 1][0] + 1 if i + 1 < len(seen) else min(lead, seen[-1][0]))
        w = max(1e-6, after - before)
        before = max(before, after)
        total, acc = total + w, acc + p * w
    return acc / total / index


def plan(own: dict[date, float], rivals: dict[int, dict[date, float]], sales: dict[date, Bookings],
         prices_seen: dict[date, list[tuple[int, float]]], capacity: float, today: date, nights: list[date],
         weights: dict[int, float] | None = None, arms: dict[date, int | None] | None = None,
         stays: dict[int, int] | None = None, arrivals: dict[date, dict[int, int]] | None = None,
         cost_eur: float | None = None) -> tuple[DemandFit | None, dict[date, LevelPlan]]:
    """own / rivals: gece → fiyat. prices_seen: gece → [(kalan gün, o gün görülen kendi fiyatı)], ilki öneriden önceki fiyat.
    cost_eur: dolu odanın otelce girilen gideri (€); yoksa alışılmış fiyatın COST kadarı sayılır."""
    index, arms, stays = market_index(rivals, weights), arms or {}, stays or {}
    records = [NightSales(d, b.sold, 1.0, b.path, b.known_from) for d, b in sales.items() if d in index]
    windows = stay_windows(stays)
    full = {n.night: m for n in records if (m := full_days(n, capacity, today))}
    blocked = {n.night: blocked_leads(full, n.night, windows, today) for n in records}
    curve = booking_curve(records, blocked, today)
    priced = []
    for r in records:
        seen = average_ratio(prices_seen.get(r.night, []), index[r.night], curve, max(0, (r.night - today).days))
        if seen or own.get(r.night):
            r.ratio = seen or own[r.night] / index[r.night]
            priced.append(r)
    records = priced
    first = [prices_seen[r.night][0][1] / index[r.night] for r in records if prices_seen.get(r.night)]
    if len(first) < 14:
        return None, {}
    ratios, kernel = {r.night: r.ratio for r in records}, stay_kernel(stays)
    feats = features(index, sorted({*nights, *ratios, *(today + timedelta(days=k) for k in range(LEVEL_NIGHTS))}))
    for r in records:
        r.felt = felt_ratio(ratios, r.night, kernel)
    anchor = statistics.median(first)
    found_rows = arrival_rows(arrivals or {}, prices_seen, index, anchor, stays, full, curve, {r.night: feats[r.night] for r in records},
                              {r.night: r.known_from for r in records}, today)

    def cost(d: date | None = None) -> float:
        """Dolu odanın gideri, otelin alışılmış fiyatının payı olarak (gece verilmezse dönemin ortası)."""
        return max(0.03, min(0.8, cost_eur / anchor / (index.get(d) or middle))) if cost_eur else COST

    middle = statistics.median(index.values())
    f = fit(records, blocked, curve, capacity, today, anchor, feats, stay_clump(stays), cost(), found_rows)
    if f is None:
        return None, {}
    by_night = {r.night: r for r in records}
    found: dict[date, tuple[NightAdvice, float]] = {}
    for d in sorted({*nights, *(today + timedelta(days=k) for k in range(LEVEL_NIGHTS))}):
        here = local_position(own, index, d)
        if here is None or d < today:
            continue
        rec = by_night.get(d)
        found[d] = advise(f, feats[d], (d - today).days, rec.sold if rec else 0, rec.felt / f.anchor - 1 if rec else None, arms.get(d), cost(d)), here
    out: dict[date, LevelPlan] = {}
    if found:
        usual = statistics.median(a.level for a, _ in found.values())  # genel düzey: önümüzdeki gecelerin ortası
        for d in nights:
            if d in found:
                a, here = found[d]
                night, a.level = a.level / usual, usual
                change = round(a.ratio * index[d] / own[d], 4) if own.get(d) and d in index else None
                out[d] = LevelPlan(round(usual / here, 4), round(night, 4), a.probe, a, change)
    return f, out
