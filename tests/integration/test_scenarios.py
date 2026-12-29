"""Bütün durumlarda öneri mantıklı mı? Senaryolar tests/sim/senaryolar.py'de; yanlış bir öneri görülünce önce oraya eklenir."""
import random
import statistics

import pytest

from app.services.market_level import market_level
from app.services.pricing import PricingInputs, compute
from tests.sim.senaryolar import LIST, H, N, S, T, judge, suggest, we

# Doğru fiyatın %20-30 kadar gerisinde kalan, bilinen durumlar: tek adımda gidilmez, sonraki günlerin önerisi tamamlar
SLOW = {"Bütün rakipler o gece x0.6", "Sezon açılıyor: rakipler her gece biraz pahalı, otel sabit (50. gece)",
        "Sezon kapanıyor: rakipler giderek ucuz, otel sabit (40. gece)", "O gece %40 pahalı kalmış"}


@pytest.mark.parametrize("s", LIST, ids=[s.name for s in LIST])
def test_scenario(s: S):
    x = suggest(s, 1, days=s.night).get(N(s.night))
    verdict, price, own, action = judge(s, x)
    assert verdict == "iyi" or (verdict == "zayıf" and s.name in SLOW), f"kendi {own}, doğru {s.right}, öneri {price} ({action}): {x and x.rationale['headline']}"


def play(rival=None, days=10, share=1.0):
    """Öneriler her gün uygulanır: (gün → gece → fiyat, yön değiştiren gece sayısı)."""
    price, was, acts, flips, chosen, rng = {}, {}, {}, 0, {}, random.Random(1)
    for i in range(days):
        was[N(i)] = dict(price)
        for d, x in suggest(S("", "", None, today=N(i), rival=rival), days=30, own_now=price or None, was=was).items():
            price.setdefault(d, x.rationale["own_price"])
            action = x.rationale["action"]
            if action in ("raise", "lower") and chosen.setdefault(d, rng.random()) < share:
                flips += acts.get(d, action) != action
                acts[d], price[d] = action, float(x.suggested_price)
    return {d: p / we(d) for d, p in price.items()}, flips


def level(prices, first=10, last=30):
    return statistics.fmean(prices[N(k)] for k in range(first, last))


def test_following_the_advice_every_day_does_not_drift():
    prices, flips = play()
    assert 97 <= level(prices) <= 103 and flips == 0


@pytest.mark.parametrize("share", [1.0, 0.5])
def test_following_a_market_wide_move_settles(share):
    prices, flips = play(lambda j, d, s: 1.3 if s >= N(2) and d >= N(2) else 1.0, share=share)
    assert flips <= 1
    assert 117 <= max(level(prices), 2 * level(prices) - 100 if share < 1 else 0) <= 140


def test_last_minute_discounts_are_not_a_market_wide_move():
    """Rakiplerin son 5 gün indirimi, uzak gecelerin pahalı olduğu anlamına gelmez."""
    prices, _ = play(lambda j, d, s: 0.75 if 0 <= (d - s).days <= 5 else 1.0)
    assert 95 <= level(prices) <= 105


def test_cancelled_event_brings_the_price_back():
    prices, _ = play(lambda j, d, s: 1.8 if d == N(20) and N(2) <= s < N(6) else 1.0)
    assert 92 <= prices[N(20)] <= 108


def _ask(own, rivals, d, gone, fixed, bump=1.0, more=0):
    """O gecenin önerisi; bump: rakipler o gece bu kadar daha pahalı, more: bu kadar rakip daha dolu."""
    seen = {j: {**p, **({d: p[d] * bump} if d in p else {})} for j, p in rivals.items()}
    lvl = market_level(own, seen, d, gone=gone + more)
    prices = [p[d] for p in seen.values() if d in p]
    known = dict(market_price=lvl.price, market_raw=lvl.raw, market_low=lvl.low, market_high=lvl.high, market_noise=lvl.noise, own_level=lvl.own_level) if lvl else {}
    return compute(PricingInputs(comp_prices=prices if len(prices) >= 2 else [], comp_gone=gone + more, comp_known=len(rivals) + more, **known, **fixed))


def test_random_states_never_give_nonsense():
    """Fiil, başlık, fiyat ve otelin sınırları her girdide birbirini tutar; rakip pahalanınca ya da dolunca öneri belirgin düşmez."""
    up = {"busy", "filling", "level_low", "compression", "night_up", "ahead", "ahead_market", "market_up", "high_demand", "price_low"}
    down = {"quiet", "level_high", "night_down", "behind", "behind_market", "market_down", "low_demand", "price_high"}
    rng = random.Random(11)
    for _ in range(1500):
        n, base = rng.choice([0, 1, 2, 3, 5, 8, 8]), rng.choice([15, 45, 100, 320, 1500])
        nights = [N(k) for k in range(-21, 45)]
        own = {d: base * we(d) * rng.uniform(0.97, 1.03) for d in nights}
        rivals = {j: {d: lv * we(d) * rng.uniform(0.96, 1.04) for d in nights} for j, lv in enumerate(base * rng.uniform(0.5, 2) for _ in range(n))}
        d, moved, gone = N(rng.randrange(0, 40)), rng.choice([1, 1, 0.6, 0.8, 1.15, 1.4, 2, 3]), 0
        for j in range(n):
            if rng.random() < rng.choice([0, 0, 0.3, 0.9]):
                rivals[j].pop(d)
                gone += 1
            else:
                rivals[j][d] *= moved * rng.uniform(0.9, 1.1)
        own[d] *= rng.choice([1, 1, 1, 0.7, 1.4, moved, 0.1, 10])
        low, high = rng.choice([None, None, 0.8 * base]), rng.choice([None, None, 1.1 * base, 1.6 * base])
        fixed = dict(own_price=own[d], lead_days=(d - T).days, own_occ=rng.choice([None, None, 0.05, 0.6, 0.9, 1.0]), special_night=rng.random() < 0.15,
                     strategy=rng.choice(["conservative", "balanced", "aggressive"]), demand_score=rng.choice([50, 50, 0, 80, 100]), min_price=low, max_price=high)

        state = (own, rivals, d, gone, fixed)
        r = _ask(*state)
        q, about = r.rationale, (round(own[d], 1), r.price, r.rationale["headline"], fixed)
        assert not (q["action"] == "raise" and (q["scenario"] in down or r.price <= own[d])), about
        assert not (q["action"] == "lower" and (q["scenario"] in up or r.price >= own[d])), about
        assert r.floor <= r.price <= r.ceiling, about
        assert not high or r.price <= high + 1, about
        assert not low or r.price >= low - 1, about
        if base * 0.5 < own[d] < base * 2:
            assert _ask(*state, bump=1.15).price >= r.price * 0.94 - 1, about
            assert _ask(*state, more=1).price >= r.price * 0.94 - 1, about


def test_price_that_is_already_right_on_a_busy_night_is_kept():
    s = S("", "", None, H, own=lambda d, seen: 155 if d == N(13) else 100 * we(d), rival=lambda j, d, seen: 1.6 if d == N(13) else 1.0)
    assert suggest(s, days=13)[N(13)].rationale["action"] == "hold"
