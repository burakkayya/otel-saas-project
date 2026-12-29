"""Otelin kendi satışından öğrenme ve otelin kendi içinde etki ölçümü."""
from __future__ import annotations

import math
import random
import statistics
from datetime import date, timedelta

from app.services import demand_model as dm
from app.services import facade, impact
from app.services.pricing import PricingInputs, compute
from app.web import rationale_drivers

D0 = date(2027, 6, 1)


SINCE = D0 - timedelta(days=D0.toordinal() % 7)  # kura haftası pazar başlar


def test_group_booking_counts_as_one_decision():
    """On odayı birden kapatan grup, on misafirin fiyatı uygun bulması değildir; yoğun günün olağan satışı ise sayılır."""
    curve = [dm.prior_share(k) for k in range(dm.MAX_LEAD + 1)]
    today = D0 + timedelta(days=30)
    past = {D0 + timedelta(days=i): {30: 1, 10: 2, 5: 2, 2: 2, 0: 3} for i in range(30)}
    night = today + timedelta(days=1)

    def counted(sold: dict[int, int], known: dict = past) -> int:
        rows = dm.arrival_rows({**known, night: sold}, {night: [(60, 100.0)]}, {night: 100.0}, 1.0, {1: 50}, {}, curve, {night: [1.0, 0.0, 0.0, 0.0]}, {night: 999}, today)
        return sum(n for _, _, n, _ in rows[0].parts)
    assert counted({20: 10}) == 1 and counted({20: 10, 5: 2}) == 3
    assert counted({5: 3, 1: 4}) == 7
    assert counted({20: 10}, known={}) == 10  # takvim yeni bağlandı: olağan satış bilinmeden grup denmez


def _poisson(rng: random.Random, lam: float) -> int:
    k, p, limit = 0, rng.random(), math.exp(-lam)
    while p > limit:
        k, p = k + 1, p * rng.random()
    return k


def _arrivals(b: float, seed: int = 1, wobble: float = 0.08, chase: float = 0.0, react: float = 0.0, nights: int = 200, rate: float = 6.0) -> list[dm._Arrival]:
    """Her giriş gününün talebi gizlidir; satışın yarısı erken, yarısı geç gelir. wobble: otelin fiyat oynatması, chase: motor erken satış
    hızlı gelince zam yapar, react: rakipler talebi yüksek gecede pahalanır."""
    rng, rows = random.Random(seed), []
    for i in range(nights):
        shock = rng.gauss(0, 0.25)
        index, half = math.exp(react * shock), rate * math.exp(shock) / 2
        early = math.exp(rng.gauss(0, wobble))
        x = early / index - 1
        n = _poisson(rng, half * math.exp(-b * x))
        late = early * max(0.8, min(1.3, 1 + chase * (n / (rate / 2) - 1)))
        y = late / index - 1
        rows.append(dm._Arrival(SINCE + timedelta(days=i), [1.0, 0.0, 0.0, math.log(index)],
                                [(0.5, x, n, 3), (0.5, y, _poisson(rng, half * math.exp(-b * y)), 0)]))
    return rows


def test_nights_are_drawn_fairly():
    """İlk iki ay sekiz haftada bir, sonra on altı haftada bir; hafta içi ve hafta sonu ayrı; özel gece kuraya girmez."""
    days = [SINCE + timedelta(days=i) for i in range(7 * 1608)]
    early, late = days[:56], days[56:]
    arms = {h: {d: dm.arm(str(h), d, since=SINCE) for d in days} for h in (7, 8)}
    for part in (True, False):
        held = [d for d in early if dm.is_weekend(d) == part and arms[7][d] == 0]
        assert len(held) == (2 if part else 5)
        nights = [arms[7][d] for d in late if dm.is_weekend(d) == part]
        assert abs(nights.count(0) / len(nights) - 1 / dm.LATER) < 0.01
        assert 0.4 < nights.count(1) / len(nights) < 0.52 and 0.4 < nights.count(-1) / len(nights) < 0.52
    assert arms[7] != arms[8] and arms[7] == {d: dm.arm("7", d, since=SINCE) for d in days}
    held = [d for d in days if arms[7][d] == 0]
    assert all(dm.arm("7", d, special=True, since=SINCE) is None for d in held)


def test_sensitivity_is_learned_from_every_price_change():
    def found(b: float, **kw) -> float:
        return statistics.median(dm.learn_sensitivity(_arrivals(b, seed=k, **kw), 1.25)[0] for k in range(9))
    assert 2.1 < found(2.6) < 3.1 and found(0.6) < 0.95
    # fiyat hiç oynamadıysa ön kabul durur
    still, sure = dm.learn_sensitivity(_arrivals(2.6, wobble=0.0), 1.25)
    assert abs(still - 1.25) < 0.15 and sure > 0.5
    # motor hızlı satılan geceye zam yapınca "pahalı gece daha çok satıyor" görünür; gecenin kendi hızı bu yanılgıyı ayıklar
    assert 1.6 < found(2.0, chase=0.4) < 2.5
    # rakipler yoğun gecede pahalanınca otel ucuz göründüğü için satmış sayılmaz
    assert 1.5 < found(2.0, react=0.4) < 2.6
    # hata payı dürüst: gerçek değer aralığın içinde
    z = [math.log(b / 2.0) / sd for b, sd in (dm.learn_sensitivity(_arrivals(2.0, seed=k, chase=0.4), 1.25) for k in range(20))]
    assert sum(abs(v) < 2 for v in z) >= 17


def test_stays_are_split_where_the_price_changed():
    night, today = D0, D0
    curve, feats = [dm.prior_share(k) for k in range(dm.MAX_LEAD + 1)], {D0: [1.0, 0.0, 0.0, 0.0]}
    seen = [(60, 100.0), (30, 100.0), (20, 120.0), (10, 120.0)]  # taramada aynı fiyat tekrar tekrar görülür
    rows = dm.arrival_rows({night: {40: 2, 15: 1, 1: 3}}, {night: seen}, {night: 100.0}, 1.0, {1: 50}, {}, curve, feats, {night: 999}, today)
    parts = rows[0].parts
    assert sum(n for _, _, n, _ in parts) == 6 and abs(sum(e for e, _, _, _ in parts) - 1) < 0.02
    assert {round(x, 2) for _, x, _, _ in parts} == {0.0, 0.2}
    assert sum(n for _, x, n, _ in parts if x > 0.1) == 4  # 20 gün kala başlayan zamdan sonra gelenler


def test_prior_trusts_the_hotels_own_level_less_when_rooms_stay_empty():
    """Dengeli otelde 1/(1−gider) çevresi; sık dolan otelde aynı düzey daha duyarlı misafir demektir. Odaları boş duran
    otelde fiyatın yüksek olma ihtimali daha fazladır."""
    def prior(rate: float) -> float:
        rows = [dm._Row(SINCE + timedelta(days=i), rate, 1.0, 0.0, 1.0, False, 0, [1.0, 0.0, 0.0, 0.0]) for i in range(60)]
        return dm.fair_sensitivity(rows, {r.night: rate for r in rows}, 20, 12.0, dm.COST)
    assert abs(prior(6) - (1 + dm.EMPTY_DOUBT) / (1 - dm.COST)) < 0.03
    assert prior(6) < prior(16) < prior(24)


def test_long_stays_count_as_fewer_proofs_and_share_neighbour_prices():
    short, long = {1: 60}, {5: 60}
    assert dm.stay_clump(long) > 2 * dm.stay_clump(short)
    kernel = dm.stay_kernel(long)
    assert abs(sum(kernel.values()) - 1) < 1e-9 and kernel[0] < dm.stay_kernel(short)[0]
    ratios = {D0 + timedelta(days=i): (1.0 if i == 10 else 1.2) for i in range(21)}
    # beş gece kalan misafir tek ucuz geceyi komşularının fiyatıyla birlikte öder
    assert 1.1 < dm.felt_ratio(ratios, D0 + timedelta(days=10), kernel) < 1.2


def test_days_without_a_free_room_are_not_read_as_no_demand():
    today, curve = D0 + timedelta(days=30), [dm.prior_share(k) for k in range(dm.MAX_LEAD + 1)]
    windows = dm.stay_windows({2: 200})
    full = dm.NightSales(D0, 10, 1.0, [(40, 6), (20, 10)])
    reopened = dm.NightSales(D0, 10, 1.0, [(40, 6), (20, 10), (12, 9), (5, 10)])  # iptal oldu, 12 ile 5 gün arası yine satıldı
    share = {}
    for name, n in (("hep açık", None), ("20 gün kala doldu", full), ("iptalle yeniden açıldı", reopened)):
        mask = {D0: dm.full_days(n, 10, today)} if n else {}
        share[name] = dm._exposure(dm.blocked_leads(mask, D0, windows, today), curve, 0)
    assert share["hep açık"] == 1.0
    assert abs(share["20 gün kala doldu"] - curve[20]) < 1e-9
    assert curve[20] < share["iptalle yeniden açıldı"] < 1.0
    # komşu gece doluysa iki gecelik konaklamaların bir bölümü bu geceyi de alamaz
    side = dm._exposure(dm.blocked_leads({D0: dm.full_days(full, 10, today)}, D0 + timedelta(days=1), windows, today), curve, 0)
    assert curve[20] < side < 1.0


def test_each_price_weighs_as_much_as_the_sales_it_faced():
    curve = [dm.prior_share(k) for k in range(dm.MAX_LEAD + 1)]
    after = 1 - curve[15]  # zamdan sonra gelen satışın payı
    assert abs(dm.average_ratio([(60, 100.0), (14, 120.0)], 100.0, curve) - (1 + 0.2 * after)) < 1e-6
    # önündeki satışın az bir bölümü yeni fiyatla geçmiş gelecek gece
    assert dm.average_ratio([(60, 100.0), (14, 120.0)], 100.0, curve, lead=13) < 1.03
    assert dm.average_ratio([], 100.0, curve) is None


def _market(rivals: int, read: float, seed: int = 3) -> tuple[dict[date, float], dict[date, float]]:
    """(gerçek pazar düzeyi, okunan rakip fiyatlarından bulunan endeks). read: fiyatın okunabilme payı."""
    rng = random.Random(seed)
    days = [D0 + timedelta(days=i) for i in range(120)]
    true = {d: (1.15 if dm.is_weekend(d) else 1.0) * math.exp(rng.gauss(0, 0.06)) for d in days}
    seen = {r: {d: 100 * (1 + r / 5) * true[d] * math.exp(rng.gauss(0, 0.12)) for d in days if rng.random() < read} for r in range(rivals)}
    return true, dm.market_index(seen)


def test_missing_rival_prices_do_not_pass_for_a_market_move():
    def miss(rivals: int, read: float) -> float:
        true, index = _market(rivals, read)
        gap = {d: math.log(index[d] / true[d]) for d in index}
        middle = statistics.median(gap.values())
        return statistics.fmean(abs(g - middle) for g in gap.values())
    true, index = _market(3, 0.5)
    middle = sorted(true)[10:-10]
    assert set(middle) <= set(index)  # hiç fiyat okunmayan gece yakın gecelerden bilinir (dönemin ucunda yakın gece azdır)
    assert miss(3, 0.5) < 0.07 and miss(8, 1.0) < 0.05
    assert statistics.fmean(index[d] for d in index if dm.is_weekend(d)) > 1.08 * statistics.fmean(index[d] for d in index if not dm.is_weekend(d))
    assert dm.market_index({}) == {} == dm.market_index({1: {d: 100.0 for d in true}})  # tek rakip pazar değildir


def _fit(**kw) -> dm.DemandFit:
    base = dict(capacity=20, anchor=1.0, b=1 / (1 - dm.COST), b_sd=0.2, shape=[math.log(12.0), 0.2, 1.0, 1.0], pivot=1.0, swing=12.0,
                curve=[dm.prior_share(k) for k in range(dm.MAX_LEAD + 1)], tried=(0.9, 1.1), room_nights=600, occupancy=0.6)
    return dm.DemandFit(**{**base, **kw})


def _night(f: dm.DemandFit, lead: int = 20, sold: float = 4, season: float = 0.0, arm: int | None = None) -> dm.NightAdvice:
    return dm.advise(f, [1.0, 0.0, season, 0.0], lead, sold, 0.0, arm)


def test_price_follows_sensitivity_within_limits():
    assert abs(_night(_fit()).ratio - 1) < 0.06                # düzey doğruysa öneri yerinde durur
    assert _night(_fit(b=0.8, b_sd=0.1)).ratio > 1.1 > 0.9 > _night(_fit(b=1.9, b_sd=0.1)).ratio
    lo, hi = _night(_fit(b=5.0, b_sd=0.05)).ratio, _night(_fit(b=0.4, b_sd=0.05)).ratio
    assert lo >= max(dm.LOWEST, 0.9 * (1 - dm.TRUST)) - 1e-3 and hi <= 1.1 * (1 + dm.TRUST) + 1e-3  # denenmemiş fiyata sınır


def test_unsure_engine_stays_close_to_the_hotels_own_price():
    """Az bilinirken otelin fiyatından uzaklaşılmaz: kaybetme ihtimali kazançtan ağır basar."""
    def move(b: float, sd: float) -> float:
        return _night(_fit(b=b, b_sd=sd, tried=(0.8, 1.25))).level - 1
    assert 0 < move(0.75, 0.5) < move(0.75, 0.1) and move(2.2, 0.1) < move(2.2, 0.5) <= 0


def test_costly_room_is_not_sold_for_less_than_it_earns():
    """Dolu odanın gideri yükseldikçe aynı otelde daha az indirim önerilir."""
    f = _fit(b=2.0, b_sd=0.1, tried=(0.7, 1.25))
    levels = [dm.advise(f, [1.0, 0.0, 0.0, 0.0], 20, 4, 0.0, None, cost).level for cost in (0.05, 0.2, 0.4)]
    assert levels[0] < levels[1] < levels[2] < 1


def test_busy_night_costs_more_and_quiet_night_less():
    f = _fit(b=1.6, shape=[math.log(18.0), 0.2, 1.0, 1.0])
    pace = [18 * math.exp(s) * dm.prior_share(20) for s in (-0.7, 0.0, 0.7)]  # her gece kendi talebinin olağan hızında dolmuş
    quiet, usual, busy = (_night(f, season=s, sold=n) for s, n in zip((-0.7, 0.0, 0.7), pace))
    assert quiet.ratio < usual.ratio < busy.ratio and quiet.demand < 12 < 20 < busy.demand
    # aynı gecenin satışı hızlı gidiyorsa talep tahmini de fiyat da yükselir
    assert _night(f, sold=14).ratio > _night(f, sold=4).ratio


def test_trial_is_small_and_shrinks_with_certainty():
    unsure, sure = _night(_fit(b_sd=0.6), arm=1), _night(_fit(b_sd=0.1), arm=1)
    assert unsure.probe == dm.PROBE and 0 < sure.probe < dm.PROBE / 3
    assert _night(_fit(), arm=-1).probe < 0 == _night(_fit(), arm=0).probe == _night(_fit()).probe
    assert abs(unsure.ratio / unsure.level - 1 - dm.PROBE) < 1e-3


def test_engine_explains_the_new_signals():
    base = dict(comp_prices=[100, 105, 95, 110], own_price=100, lead_days=20, market_price=100, market_noise=0.0, own_level=100, own_occ=0.8)
    up = compute(PricingInputs(**base, level_factor=1.10, demand_rooms=15, rooms=20))
    assert up.price == 110 and up.rationale["scenario"] == "level_low"
    fill = compute(PricingInputs(**base, level_factor=1.0, scarcity=1.12, demand_rooms=31, rooms=20))
    assert fill.rationale["scenario"] == "filling" and "31 oda" in fill.rationale["headline"]
    assert not any("beklenen talep" in d["text"] for d in rationale_drivers(fill.rationale, 5, True))  # başlık söylüyor
    calm = compute(PricingInputs(**base, level_factor=1.0, scarcity=0.88, demand_rooms=7, rooms=20))
    assert calm.price < 92 and calm.rationale["scenario"] == "quiet" and "7 oda" in calm.rationale["headline"]
    tried = compute(PricingInputs(**base, level_factor=1.0, trial=0.08))
    assert tried.price == 108 and tried.rationale["scenario"] == "trial" and "Fiyat denemesi" in tried.rationale["headline"]
    both = rationale_drivers(compute(PricingInputs(**base, level_factor=1.10, trial=0.08)).rationale, 6)
    assert any("Fiyat denemesi" in d["text"] for d in both)  # deneme her zaman söylenir
    held = compute(PricingInputs(**base, level_factor=1.10, control=True))
    assert held.price == 100 and held.rationale["action"] == "hold" and held.rationale["scenario"] == "control"
    careful = compute(PricingInputs(**base, level_factor=1.10, strategy="conservative"))
    assert 103 <= careful.price < up.price
    # düzey az geceyle öğrenildiyse "yüksek güven" denmez
    assert up.rationale["confidence"] == "high"
    assert compute(PricingInputs(**base, level_factor=1.10, level_known=0.3)).rationale["confidence"] == "medium"
    # toplama tablosu yeni satırla da tam tutar
    rows = facade.price_sum(up.rationale, up.price)
    assert [facade.OWN_SALES, "+€10"] in rows
    assert any("Kendi satışınıza göre" in d["text"] for d in rationale_drivers(up.rationale, 5))
    assert not any("Kendi satışınıza göre" in d["text"] for d in rationale_drivers(up.rationale, 5, True))  # başlık söylüyor


def _nights(effect: float, seed: int, weeks: int = 24, more: float = 0.0) -> list[impact.NightResult]:
    rng = random.Random(seed)
    out = []
    for i in range(weeks * 7):
        d = D0 + timedelta(days=i)
        held = dm.arm(str(seed), d, since=SINCE) == 0
        value = 0.6 * (1 if held else 1 + effect) * rng.lognormvariate(0, 0.2)
        out.append(impact.NightResult(d, held, value, min(1.0, max(0.0, rng.gauss(0.55 + (0 if held else more), 0.12)))))
    return out


def test_measurement_finds_a_real_effect_and_no_false_one():
    assert impact.measure(_nights(0.2, 1, weeks=2), since=SINCE)["status"] == "collecting"
    found = [impact.measure(_nights(0.15, s), since=SINCE) for s in range(30)]
    assert sum(r["low_pct"] <= 15 <= r["high_pct"] for r in found) >= 25
    nothing = [impact.measure(_nights(0.0, s), since=SINCE) for s in range(60)]
    assert sum(r["significant"] for r in nothing) <= 12
    joint = impact.pooled(found)
    assert joint["significant"] and joint["low_pct"] < 15 < joint["high_pct"]
    assert impact.pooled(found[:1]) is None


def test_measurement_also_reports_occupancy():
    found = [impact.measure(_nights(0.0, s, more=0.1, weeks=32), since=SINCE)["occ"] for s in range(30)]
    assert sum(o["low"] <= 10 <= o["high"] for o in found) >= 24
    assert sum(o["significant"] for o in found) >= 24
    nothing = [impact.measure(_nights(0.0, s), since=SINCE)["occ"] for s in range(60)]
    assert sum(o["significant"] for o in nothing) <= 12
