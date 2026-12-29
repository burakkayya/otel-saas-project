"""Kapalı devre otel benzetimi: iCal takvimi bağlıymış gibi, satışın fiyata gerçekten tepki verdiği sanal oteller.

Motor yalnız canlıda göreceğini görür: rakiplerin Google fiyatı, otelin kendi fiyatı ve takvimde kapanan geceler.
Gerçek talep, duyarlılık ve doğru fiyat motordan gizlidir; sonuç bunlara göre ölçülür. Aynı misafirler her politikada
aynı gün aynı niyetle gelir, fark yalnız fiyattan doğar. Sayılar benzetimdir, gerçek otelde gelir vaadi değildir.

Kullanım: World(seed, miss) ile otel kurulur, run(world, new_engine(world)) motorla, run(world, None) motorsuz oynatır.
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta

DAY0 = date(2027, 3, 1)
HORIZON = 60
WARMUP = 56   # motor devreye girmeden önce otelin kendi fiyatıyla satış yaptığı gün
DAYS = 182    # motorla geçen gün

KINDS = {  # mevsim genliği, rezervasyonun ortanca kalan günü, ortalama konaklama, hafta sonu talebi, geceden geceye oynama
    "şehir": (0.10, 10, 1.8, 0.95, 0.30),
    "kıyı": (0.45, 25, 3.5, 1.15, 0.22),
    "iç bölge": (0.20, 15, 1.7, 1.45, 0.32),
}


EVENTS = {
    "patlama": "60. günden sonra talep %60 artar",
    "savaş": "60. günde rakipler fiyatı %22 kırar, misafirin gözündeki pazar fiyatı da düşer",
    "grup": "haftada bir, odaların %30–60'ını tek seferde kapatan fiyata bakmayan grup",
    "eksik": "yalnız üç rakip var ve fiyatlarının yarısı okunamıyor",
    "bakım": "odaların %40'ı üç hafta satışa kapanır; takvimde satılmış gibi görünür",
}
CLOSED = 2.0  # iptal payı yerine: satış değil, kapatılan oda (gelir getirmez)


def _poisson(rng: random.Random, lam: float) -> int:
    if lam > 30:
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


@dataclass
class World:
    """Bir otelin gerçeği. miss: otelin sezon boyu yanlışlığı (−0,2: olması gerekenden %20 ucuz)."""
    seed: int
    miss: float
    kind: str = ""
    rooms: int = 0
    load: float = 0.0        # doğru fiyatta talep / oda
    eta: float = 0.0         # pazara göre fiyat duyarlılığı
    cost: float = 0.0
    base: float = 0.0
    season: dict = field(default_factory=dict)
    shock: dict = field(default_factory=dict)
    fair: dict = field(default_factory=dict)       # misafirin bu otel için pazar fiyatı saydığı (gerçek) düzey
    rivals: dict = field(default_factory=dict)     # rakip -> gece -> (uzak fiyat, yakın fiyat, doluyor mu)
    own: dict = field(default_factory=dict)
    special: set = field(default_factory=set)
    guests: dict = field(default_factory=dict)     # rezervasyon günü -> [(giriş, gece, eşik)]
    best_ratio: float = 1.0
    steep: bool = False      # misafir pazar fiyatının üstünde birden vazgeçer (motorun varsaydığı eğri değil)
    drop: float = 0.0        # 90. günden sonra talep bu kadar düşer
    event: str = ""          # beklenmedik koşul (EVENTS)

    def __post_init__(self) -> None:
        rng = random.Random(f"dünya{self.seed}")
        self.kind = self.kind or rng.choice(list(KINDS))
        amp, lead_median, stay, weekend, wobble = KINDS[self.kind]
        self.rooms = self.rooms or rng.choice([8, 12, 16, 20, 20, 30, 45])
        self.load = self.load or rng.uniform(0.3, 1.35)
        self.eta = self.eta or rng.uniform(1.0, 3.0)
        drawn = rng.uniform(0.10, 0.25)
        self.cost = self.cost or drawn
        self.base = rng.choice([45, 70, 95, 130, 180])
        first, last = -WARMUP - HORIZON, DAYS + HORIZON + 10
        self.nights = [DAY0 + timedelta(days=i) for i in range(first, last)]
        phase = rng.uniform(100, 170)
        for i, d in zip(range(first, last), self.nights):
            self.season[d] = 1 + amp * math.sin((i - phase + 91) / 365 * 2 * math.pi)
            self.shock[d] = rng.gauss(0, wobble)
        for _ in range(5):  # özel geceler
            d0 = rng.randrange(first, last - 3)
            for k in range(rng.choice([1, 2, 3])):
                d = DAY0 + timedelta(days=d0 + k)
                self.shock[d] = rng.uniform(0.5, 0.9)
                self.special.add(d)
        react = {j: rng.uniform(0.15, 0.6) for j in range(8)}
        for j in range(8):
            level, noise, run = self.base * math.exp(rng.gauss(0, 0.35)), 0.0, {}
            we = rng.uniform(1.0, 1.15)
            for d in self.nights:
                noise = 0.7 * noise + rng.gauss(0, 0.035)
                p = level * self.season[d] ** 0.8 * (we if d.weekday() in (4, 5) else 1) * math.exp(noise)
                late = p * math.exp(react[j] * self.shock[d] * 0.8)
                full = rng.random() < 0.05 + 0.6 * max(0.0, self.shock[d] - 0.15) + 0.15 * max(0, self.season[d] - 1)
                run[d] = (p * math.exp(react[j] * self.shock[d] * 0.25), late, rng.randrange(0, 20) if full else -1)
            self.rivals[j] = run
        q = math.exp(rng.gauss(0, 0.2))
        for d in self.nights:
            self.fair[d] = q * statistics.median(self.rivals[j][d][1] / statistics.median(self.rivals[j][x][1] for x in self.nights[::7])
                                                 for j in range(8)) * self.base
        # Otelin sabit konumu için en iyi oran; sonra üzerine yanlışlık eklenir
        self.best_ratio = max((0.4 + 0.02 * k for k in range(90)), key=lambda r: sum(self._profit(d, r) for d in self.nights[WARMUP + HORIZON:-HORIZON:3]))
        for d in self.nights:
            shape = self.season[d] ** 0.8 * (1.07 if d.weekday() in (4, 5) else 1)
            ref = statistics.fmean(self.fair[x] / (self.season[x] ** 0.8) for x in self.nights[::11])
            self.own[d] = round(ref * shape * self.best_ratio * (1 + self.miss) * math.exp(rng.gauss(0, 0.03)), 1)
        wmax = math.exp(self.eta * 0.6)
        for d in self.nights:
            lam = self.rooms * self.load * self.demand(d) / stay * wmax
            for _ in range(_poisson(rng, lam)):
                lead = min(120, int(lead_median * math.exp(rng.gauss(0, 0.9))))
                n = 1
                while rng.random() > 1 / stay and n < 10:
                    n += 1
                self.guests.setdefault(d - timedelta(days=lead), []).append((d, n, rng.random() * wmax, rng.random()))
        if self.event:
            self.surprise()

    def surprise(self) -> None:
        """Beklenmedik koşul: talep ve pazar değişir, otelin kendi fiyatı değişmez (o da habersizdir)."""
        rng = random.Random(f"koşul{self.seed}")
        live = [d for d in self.nights if DAY0 <= d <= DAY0 + timedelta(days=DAYS)]
        if self.event == "patlama":
            for day, arriving in self.guests.items():
                extra = [(d, n, u, rng.random()) for d, n, u, _ in arriving if day > DAY0 + timedelta(days=60) and rng.random() < 0.6]
                arriving += extra
        elif self.event == "savaş":
            for d in live[60:]:
                self.fair[d] *= 0.86
        elif self.event == "grup":
            for d in live[7::7]:
                day, size = d + timedelta(days=rng.randrange(0, 5)), round(self.rooms * rng.uniform(0.3, 0.6))
                self.guests.setdefault(day - timedelta(days=rng.randrange(10, 45)), []).extend([(day, rng.choice([1, 2]), -1.0, 0.5)] * size)
        elif self.event == "bakım":
            start = live[rng.randrange(20, 110)]
            self.guests.setdefault(start - timedelta(days=5), [])[:0] = [(start, 21, -1.0, CLOSED)] * round(self.rooms * 0.4)

    def accepts(self, r: float, night: date) -> float:
        """Fiyatı pazarın r katı olan geceyi alacak misafirlerin payı (r = 1 iken 1)."""
        p = 2 / (1 + math.exp(2 * self.eta * (r - 1))) if self.steep else math.exp(-self.eta * (r - 1))
        return p * (1 - self.drop) if self.drop and night > DAY0 + timedelta(days=90) else p

    def demand(self, d: date) -> float:
        we = KINDS[self.kind][3]
        return self.season[d] ** 1.5 * math.exp(self.shock[d]) * (we if d.weekday() in (4, 5) else (7 - 2 * we) / 5)

    def _profit(self, d: date, r: float) -> float:
        lam = self.rooms * self.load * self.demand(d) * math.exp(-self.eta * (r - 1))
        sd = math.sqrt(lam * 1.6) or 1
        z = (self.rooms - lam) / sd
        sold = lam - sd * (math.exp(-z * z / 2) / 2.5066 - z * (0.5 - 0.5 * math.erf(z / 1.41421)))
        return (r - self.cost) * self.fair[d] * max(0.0, sold)

    def oracle(self, d: date) -> float:
        """Talebi ve duyarlılığı bilen birinin fiyatı."""
        return self.fair[d] * max((0.4 + 0.04 * k for k in range(50)), key=lambda r: self._profit(d, r))

    def rival_prices(self, today: date, back: int = WARMUP + 10) -> dict[int, dict[date, float | None]]:
        out = {}
        war = self.event == "savaş" and today >= DAY0 + timedelta(days=60)
        for j, run in self.rivals.items():
            if self.event == "eksik" and j > 2:
                continue
            out[j] = {}
            for k in range(-back, HORIZON + 1):
                d = today + timedelta(days=k)
                if d in run:
                    if self.event == "eksik" and hash((j, d.toordinal(), today.toordinal() // 7)) % 2:
                        continue
                    far, late, full_at = run[d]
                    if war and d >= DAY0 + timedelta(days=60):
                        far, late = far * 0.78, late * 0.78
                    lead = max(0, k)
                    w = math.exp(-lead / 15)
                    out[j][d] = None if lead <= full_at else round(far * (1 - w) + late * w, 1)
        return out


def run(world: World, policy, every: int = 3, apply_share: float = 1.0, days: int = DAYS, connected: date | None = None,
        observer=None) -> dict:
    """policy(view) -> {gece: fiyat}. None ise otel kendi fiyatıyla devam eder.
    apply_share: önerisi uygulanan gecelerin payı (gece başına bir kez karar verilir). connected: takvimin bağlandığı gün.
    observer(view): her günün sonunda çağrılır (veritabanı sınaması için)."""
    price = dict(world.own)
    sold: dict[date, int] = {}
    path: dict[date, list[tuple[int, int]]] = {}
    paid: dict[date, float] = {}
    stays: dict[date, dict[int, int]] = {}  # rezervasyon günü → konaklama süresi → sayısı
    arrivals: dict[date, dict[int, int]] = {}  # giriş günü → rezervasyonun yapıldığı kalan gün → duran konaklama
    ledger: dict[int, tuple[date, int]] = {}  # duran rezervasyonlar: sıra no → (giriş, gece)
    seen_ratio: dict[date, list[tuple[int, float]]] = {}
    cancels: dict[date, list] = {}
    first = DAY0 - timedelta(days=WARMUP + HORIZON)
    for i in range(WARMUP + HORIZON + days):
        today = first + timedelta(days=i)
        live = today >= DAY0
        new = today + timedelta(days=HORIZON)  # taramaya yeni giren gece önce otelin kendi fiyatıyla görülür, öneri ondan sonra gelir
        if new in price:
            seen_ratio[new] = [(HORIZON, price[new])]
        if live and policy is not None and (today - DAY0).days % every == 0:
            for d, p in policy(View(world, today, price, sold, path, seen_ratio, connected, stays, arrivals)).items():
                if apply_share >= 1 or random.Random(f"uyum{world.seed}{d}").random() < apply_share:
                    price[d] = p
        for ci, n, paid_nights, key, booked in cancels.pop(today, []):
            ledger.pop(key)
            arrivals[ci][(ci - booked).days] -= 1
            for k in range(n):
                d = ci + timedelta(days=k)
                sold[d] -= 1
                paid[d] -= paid_nights[k]
                path.setdefault(d, []).append(((d - today).days, sold[d]))
        for ci, n, u, c in world.guests.get(today, []):
            stay = [ci + timedelta(days=k) for k in range(n)]
            if any(sold.get(d, 0) >= world.rooms or d not in price for d in stay):
                continue
            r = statistics.fmean(price[d] / world.fair[d] for d in stay)
            if u < world.accepts(r, ci):
                worth = 0.0 if c == CLOSED else 1.0
                stays.setdefault(today, {}).setdefault(n, 0)
                stays[today][n] += 1
                key = len(ledger) + 10 ** 6 * (i + 1)
                ledger[key] = (ci, n)
                arrivals.setdefault(ci, {}).setdefault((ci - today).days, 0)
                arrivals[ci][(ci - today).days] += 1
                for d in stay:
                    sold[d] = sold.get(d, 0) + 1
                    paid[d] = paid.get(d, 0.0) + price[d] * worth
                    path.setdefault(d, []).append(((d - today).days, sold[d]))
                if c < 0.08 and ci > today + timedelta(days=2):
                    when = today + timedelta(days=1 + int(c / 0.08 * ((ci - today).days - 1)))
                    cancels.setdefault(when, []).append((ci, n, [price[d] for d in stay], key, today))
        for k in range(HORIZON):
            d = today + timedelta(days=k)
            if d in price and (d not in seen_ratio or seen_ratio[d][-1][1] != price[d]):  # yalnız değişen fiyat yazılır
                seen_ratio.setdefault(d, []).append((k, price[d]))
        if observer is not None:
            view = View(world, today, price, sold, path, seen_ratio, connected, stays, arrivals)
            view.ledger = ledger
            observer(view)
    def total(lo: int, hi: int) -> float:
        return sum(paid.get(d, 0.0) - world.cost * world.fair[d] * sold.get(d, 0)
                   for d in (DAY0 + timedelta(days=k) for k in range(lo, hi)))
    return {"path": path, "prices_seen": seen_ratio, "profit": total(0, days), "late": total(days // 2, days), "price": price, "sold": sold, "paid": paid,
            "occ": statistics.fmean(sold.get(DAY0 + timedelta(days=k), 0) / world.rooms for k in range(days))}


class View:
    """Motorun canlıda gördüğü: fiyatlar ve takvim. Gerçek talep burada yoktur."""

    def __init__(self, world: World, today: date, price: dict, sold: dict, path: dict, prices_seen: dict,
                 connected: date | None = None, stays: dict | None = None, arrivals: dict | None = None):
        self._arrivals = arrivals or {}
        self._before = None
        self.prices_seen, self.connected = prices_seen, connected
        self.stays: dict[int, int] = {}
        for day, counts in (stays or {}).items():
            if (connected is None or day > connected) and (today - day).days <= 90:
                for n, c in counts.items():
                    self.stays[n] = self.stays.get(n, 0) + c
        self.today, self.rooms, self.price = today, world.rooms, price
        self.special = {d for d in world.special if d.toordinal() % 2}  # özel gecelerin yarısı takvimde bilinir
        self.quotes = world.rival_prices(today)
        self.rivals = {j: {d: p for d, p in v.items() if p} for j, v in self.quotes.items()}
        self._sold, self._path = sold, path

    def sold(self, d: date) -> int:
        return self._sold.get(d, 0)

    def bookings(self, d: date):
        """Takvimin gösterdiği: her gün kaç oda dolu. İptal olan oda takvimde yeniden açılır ve bu da izlenir; bağlanmadan
        önceki gecelerin kendisi, öncesinde kapananların hangi gün kapandığı görünmez."""
        from app.services.demand_model import Bookings

        known = (d - self.connected).days if self.connected else 999
        if known < 0:
            return None
        path = [(min(k, known), n) for k, n in self._path.get(d, [])]
        return Bookings(self.sold(d), path, known)

    def arrivals(self) -> dict[date, dict[int, int]]:
        """Takvim bağlandıktan sonra yapılan ve duran konaklamalar: giriş günü → {kaç gün kala ayırtıldığı: sayısı}."""
        return {d: {k: n for k, n in v.items() if n and (self.connected is None or d - timedelta(days=k) > self.connected)}
                for d, v in self._arrivals.items()}

    def gone(self, d: date) -> int:
        return sum(1 for v in self.quotes.values() if d in v and v[d] is None)

    def level(self, d: date, own: dict, world: World, since: date | None = None):
        """Yayındaki pazar hesabı (generate_for_hotel ile aynı girdiler): dolan rakipler ve önceki haftalarda görülen fiyatlar.
        since: otelin izlenmeye başladığı gün (yeni bağlanan otel)."""
        from app.services.market_level import EARLY_LOOKS, LEAD_BAND, LOOKS, market_level
        from app.services.pricing import unusual_gone

        if self._before is None:
            self._before = {}
            old = [b for b in LOOKS if since is None or self.today - timedelta(days=b) >= since]
            for back in old or [b for b in EARLY_LOOKS if self.today - timedelta(days=b) >= since]:
                then = self.today - timedelta(days=back)
                mine = {}
                for k in range(HORIZON + LEAD_BAND):
                    n = then + timedelta(days=k)
                    if p := [p for lead, p in self.prices_seen.get(n, []) if lead >= k]:
                        mine[n] = p[-1]
                if mine:
                    self._before[back] = (mine, {j: {n: p for n, p in q.items() if p} for j, q in world.rival_prices(then, 0).items()})
            nights = {n for q in self.quotes.values() for n in q}
            self._gone = {n: (self.gone(n), sum(n in q for q in self.quotes.values())) for n in nights if n >= self.today}
        return market_level(own, self.rivals, d, gone=self.gone(d), extra=unusual_gone(self._gone, d), today=self.today, seen=self._before)

    def seen_full(self, back: int = 35) -> tuple[int, int]:
        """Son gecelerden kaçında otel, geceye bir gün kala Google'da satışta görünmüyordu? (takvim gerekmez)"""
        n = 0
        for k in range(1, back + 1):
            at = [s for lead, s in self._path.get(self.today - timedelta(days=k), []) if lead >= 1]
            n += bool(at) and at[-1] >= self.rooms
        return n, back

    def position(self, lo: int, hi: int) -> float:
        """Otelin fiyatı ÷ rakiplerin ortancası, bugünden lo..hi gün ötedeki gecelerde."""
        out = []
        for k in range(lo, hi + 1):
            d = self.today + timedelta(days=k)
            q = [p[d] for p in self.rivals.values() if d in p]
            if len(q) >= 2 and d in self.price:
                out.append(self.price[d] / statistics.median(q))
        return statistics.median(out) if out else 1.0

    def squeeze(self, d: date) -> float:
        q = [v[d] for v in self.quotes.values() if d in v]
        return sum(1 for p in q if p is None) / len(q) if q else 0.0


# ------------------------------------------------------------------------------------------------ politikalar
def oracle_policy(world: World):
    fixed = {}

    def policy(v: View) -> dict[date, float]:
        for k in range(HORIZON + 1):
            d = v.today + timedelta(days=k)
            if d not in fixed:
                fixed[d] = world.oracle(d)
        return {d: p for d, p in fixed.items() if d >= v.today}
    return policy


def engine_inputs(v: View, d: date, level, occ_near: float | None, occ: float, **extra):
    from app.services.pricing import PricingInputs

    prices = [p[d] for p in v.rivals.values() if d in p]
    return PricingInputs(comp_prices=prices if len(prices) >= 2 else [], own_price=v.price[d], lead_days=(d - v.today).days,
                         market_price=level.price if level else None, market_noise=level.noise if level else None,
                         own_level=level.own_level if level else None, market_raw=level.raw if level else None,
                         market_low=level.low if level else None, market_high=level.high if level else None, market_shift=getattr(level, "shift", 1.0),
                         comp_known=len(prices) + v.gone(d), special_night=d in v.special, own_occ=occ,
                         compression=v.squeeze(d), comp_gone=v.gone(d), expected_occ=occ_near, **extra)


def old_engine(world: World, sees_occupancy: bool = True, signs: bool = True, rating_error: float = 0.35, since: date | None = None, typed: bool = False):
    """Takvimsiz motor: pazarı izler, otelin alışılmış konumunu korur. Canlıda takvimsiz otelin doluluğu görülmez (sees_occupancy=False)."""
    from app.services import blind_level
    from app.services.pricing import compute

    # Puanı ve yıldızı aynı olan otellerin fiyatı: doğru düzeyi kaba bir hatayla gösterir (gerçek Beyoğlu: log hata 0,33)
    rated = math.exp(random.Random(f"puan{world.seed}").gauss(0, rating_error)) * world.best_ratio

    def policy(v: View) -> dict[date, float]:
        own = {d: p for d, p in v.price.items() if -40 <= (d - v.today).days <= HORIZON}
        out, blind = {}, None
        if signs and not sees_occupancy:
            ahead = [v.today + timedelta(days=k) for k in range(30)]
            gap = statistics.median(v.price[d] / world.fair[d] for d in ahead) / rated - 1
            back = 35 if since is None else min(35, (v.today - since).days)
            blind = blind_level.judge(*v.seen_full(back), gap, v.position(0, 30) / v.position(-35, -1),
                                      statistics.fmean(v.sold(v.today - timedelta(days=j)) for j in range(1, 36)) / v.rooms if typed else None)
        for k in range(HORIZON + 1):
            d = v.today + timedelta(days=k)
            near = statistics.median(v.sold(d + timedelta(days=j)) / v.rooms for j in range(-10, 11) if j) if sees_occupancy else None
            res = compute(engine_inputs(v, d, v.level(d, own, world, since), near, v.sold(d) / v.rooms if sees_occupancy else None, blind_factor=blind.factor if blind else 1.0, rise_share=blind.rise if blind else 1.0))
            if res.rationale["action"] != "hold":
                out[d] = res.price
        return out
    return policy


LEARN = 150  # own_sales.LEARN_DAYS


def new_engine(world: World, log: list | None = None, knows_cost: bool = False):
    """Yayındaki motor: pazar düzeyi + otelin kendi satışından öğrenilen talep ve duyarlılık (demand_model). knows_cost: otel oda giderini girdi."""
    from app.services import demand_model
    from app.services.pricing import compute

    spent = world.cost * statistics.median(world.fair.values()) if knows_cost else None

    def policy(v: View) -> dict[date, float]:
        own = {d: p for d, p in v.price.items() if -LEARN <= (d - v.today).days <= HORIZON}
        rivals = {j: {d: p for d, p in q.items() if p} for j, q in world.rival_prices(v.today, LEARN).items()}
        nights = [v.today + timedelta(days=k) for k in range(HORIZON + 1)]
        window = [v.today + timedelta(days=k) for k in range(-LEARN, HORIZON + 1)]
        key = str(world.seed)
        arms = {d: demand_model.arm(key, d, d in v.special, DAY0) for d in window}
        sales = {d: b for d in window if (b := v.bookings(d))}
        f, plans = demand_model.plan(own, rivals, sales, v.prices_seen, v.rooms, v.today, nights, arms=arms, stays=v.stays, arrivals=v.arrivals(), cost_eur=spent)
        if log is not None:
            log.append((v.today, f))
        out = {}
        for d in nights:
            p = plans.get(d)
            near = [v.sold(d + timedelta(days=j)) / v.rooms for j in range(-10, 11) if j]
            res = compute(engine_inputs(v, d, v.level(d, own, world), statistics.median(near), v.sold(d) / v.rooms,
                                        level_factor=p.level if p else None, scarcity=p.scarcity if p else 1.0, trial=p.trial if p else 0.0, sales_change=p.change if p else None,
                                        control=arms[d] == 0))
            if res.rationale["action"] != "hold":
                out[d] = res.price
        return out
    return policy


def summary(rows: list[dict], names: list[str]) -> str:
    out = []
    keys = sorted({r["miss"] for r in rows})
    out.append("otelin yanlışlığı".ljust(20) + "".join(n.rjust(26) for n in names))
    for key in [*keys, None]:
        sel = [r for r in rows if key is None or r["miss"] == key]
        line = (f"%{key * 100:+.0f}" if key is not None else "hepsi").ljust(6) + f"({len(sel)} otel)".ljust(14)
        for n in names:
            g = [r[n] / r["kendi"] - 1 for r in sel]
            late = [r[n + "_son"] / r["kendi_son"] - 1 for r in sel]
            line += f"{statistics.fmean(g) * 100:+6.1f}% son {statistics.fmean(late) * 100:+5.1f}% kötü {sum(x < -0.02 for x in g):2d}".rjust(26)
        out.append(line)
    return "\n".join(out)
