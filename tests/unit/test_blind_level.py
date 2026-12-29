"""Takvimi olmayan otelin düzeyi, oynak şehir ve ilk hafta."""
import random
from datetime import date, timedelta

from app.services.blind_level import (
    EMPTY_RISE,
    MAX_FALL,
    MAX_RISE,
    QUIET_RISE,
    BlindLevel,
    headline,
    judge,
    moved,
    seen_full,
    value_gap,
)
from app.services.market_level import market_level
from app.services.pricing import PricingInputs, compute

TODAY = date(2027, 3, 1)


def past(full=(), days=35):
    return {TODAY - timedelta(days=k): None if k in full else 80.0 for k in range(1, days + 1)}


# ------------------------------------------------------------------ sık dolan ucuz, hiç dolmayan ve pahalı olan yüksek
def test_often_full_hotel_is_raised_and_never_beyond_the_limit():
    few, many = judge(7, 35).factor, judge(16, 35).factor
    assert few == 1.0 < many <= 1 + MAX_RISE
    assert judge(35, 35).factor == 1 + MAX_RISE


def test_never_full_hotel_is_lowered_only_when_its_guests_rate_cheaper_hotels_the_same():
    assert judge(0, 35).factor == 1.0                     # tek başına "dolmuyor" yetmez
    assert judge(0, 35, gap=0.10).factor == 1.0
    assert 1 - MAX_FALL <= judge(0, 35, gap=0.45).factor < 1.0
    assert judge(6, 35, gap=0.45).factor == 1.0           # doluyorsa fiyatı hak ediyordur


def test_too_few_nights_say_nothing():
    assert judge(10, 14, gap=0.9).factor == 1.0


def test_correction_already_made_is_not_asked_again():
    assert judge(16, 35, moved=1.2).factor == 1.0
    assert judge(0, 35, gap=0.45, moved=0.7).factor == 1.0


def test_closed_hotel_and_weekly_closed_day_are_not_full_nights():
    assert seen_full(past(full=(3, 9, 20)), TODAY) == (3, 35)
    full, nights = seen_full(past(full=range(5, 20)), TODAY)      # on beş gece üst üste: kapalı
    assert (full, nights) == (0, 20)
    saturdays = [k for k in range(1, 36) if (TODAY - timedelta(days=k)).weekday() == 5]
    assert seen_full(past(full=saturdays), TODAY)[0] == 0         # cumartesi tek gece satmıyor


def test_position_change_is_measured_against_rivals():
    days = [TODAY + timedelta(days=k) for k in range(-35, 31)]
    rivals = {i: dict.fromkeys(days, 100.0) for i in range(3)}
    own = {d: 80.0 if d < TODAY else 96.0 for d in days}
    assert abs(moved(own, rivals, TODAY) - 1.2) < 1e-6
    assert moved({}, rivals, TODAY) == 1.0


def test_value_gap_finds_the_overpriced_hotel():
    rng = random.Random(4)
    peers = [{"stars": s, "rating": r, "votes": v, "price": 40 * 1.3 ** (s - 3) * 1.6 ** (r - 4)}
             for s, r, v in ((rng.choice((2, 3, 4, 5)), rng.uniform(3.2, 4.8), rng.randrange(20, 900)) for _ in range(30))]
    fair = value_gap({"stars": 3, "rating": 4.0, "votes": 200, "price": 40}, peers)
    dear = value_gap({"stars": 3, "rating": 4.0, "votes": 200, "price": 60}, peers)
    assert abs(fair) < 0.08 and 0.38 < dear < 0.62
    assert value_gap({"stars": 3, "rating": 4.0, "votes": 200, "price": 60}, peers[:8]) is None
    assert value_gap({"stars": 3, "rating": None, "price": 60}, peers) is None


def test_reason_says_what_was_seen():
    assert "Son 35 gecenin 16 tanesinde" in headline(BlindLevel(1.1, 16, 35))
    assert "hiç dolmadınız" in headline(BlindLevel(0.9, 0, 35, 0.4)) and "%40 pahalısınız" in headline(BlindLevel(0.9, 0, 35, 0.4))


# ------------------------------------------------------------------ otelcinin yazdığı ortalama doluluk
def test_half_empty_hotel_gets_half_the_raise_and_an_earlier_cut():
    assert judge(2, 35, filled=0.4).rise == EMPTY_RISE and judge(2, 35, filled=0.8).rise == 1.0
    assert judge(2, 35, gap=0.3, filled=0.4).factor < 1.0 == judge(2, 35, gap=0.3).factor
    assert judge(0, 35, gap=0.45, filled=0.8).factor == 1.0  # dolu otel pahalı değildir
    assert "ortalama %40'i dolu" in headline(judge(2, 35, gap=0.3, filled=0.4))


def _price(share, own=80.0, level=80.0, market=90.0):
    return compute(PricingInputs(comp_prices=[100.0] * 8, own_price=own, own_level=level, market_price=market, market_raw=market, market_low=market * .97,
                                 market_high=market * 1.03, market_noise=0.03, comp_known=8, lead_days=20, rise_share=share)).price


def test_raise_is_halved_but_cuts_and_typing_errors_are_not():
    assert 80 < _price(0.5) < _price(1.0)
    assert _price(0.5, market=60.0) == _price(1.0, market=60.0) < 80
    assert _price(0.5, own=8.0) == _price(1.0, own=8.0)


# ------------------------------------------------------------------ oynak şehir ve ilk hafta
def _market(jump, agree=8):
    days = [TODAY + timedelta(days=k) for k in range(40)]
    night, rng = days[20], random.Random(2)
    rivals = {i: {d: round(100 * rng.uniform(0.75, 1.3)) for d in days} for i in range(8)}
    for i in range(8):
        rivals[i][night] = 100 * (jump if i < agree else 1)
    return market_level(dict.fromkeys(days, 80.0), rivals, night)


def test_rivals_moving_together_are_believed_even_in_a_volatile_city():
    together, split = _market(1.5), _market(1.5, agree=4)
    assert together.price > 80 * 1.3
    assert together.noise < split.noise and split.price < together.price


def test_first_week_follows_a_falling_market_but_waits_before_raising():
    days = [TODAY + timedelta(days=k) for k in range(-10, 40)]
    own = dict.fromkeys(days, 80.0)
    old = {i: dict.fromkeys(days, 100.0) for i in range(6)}
    seen = {3: (own, old), 2: (own, old)}

    def price(k):
        now = {i: {d: 100.0 * k for d in days} for i in range(6)}
        return market_level(own, now, TODAY + timedelta(days=15), today=TODAY, seen=seen).price

    assert price(0.75) < 72
    assert price(1.3) == 80


# ------------------------------------------------------------------ sakin otelde zam
def test_hotel_that_never_fills_gets_a_smaller_raise_step_by_step():
    shares = [judge(f, 35).rise for f in (0, 1, 2, 3, 5)]
    assert shares[0] == QUIET_RISE and shares == sorted(shares) and shares[-1] == 1.0
    assert judge(0, 14).rise == 1.0  # az gece görülmüşse kısılmaz
    assert judge(0, 35, filled=0.8).rise == 1.0 and judge(0, 35, filled=0.3).rise == EMPTY_RISE  # otelci söylediyse onun sayısı


def suggest(market, rise, **kw):
    base = dict(comp_prices=[market * k for k in (0.9, 1, 1, 1.1)], own_price=100.0, own_level=100.0, market_price=market, market_raw=market, market_low=market,
                market_high=market, market_noise=0.02, lead_days=14, comp_known=8, rise_share=rise)
    return compute(PricingInputs(**{**base, **kw})).price


def test_quiet_hotel_still_follows_the_crowded_night():
    assert suggest(110, QUIET_RISE) < suggest(110, 1.0)                                    # sıradan gece: küçük zam
    assert suggest(135, QUIET_RISE) == suggest(135, 1.0) > 115                             # bölge bu gece yoğun: zam kısılmaz
    assert suggest(110, QUIET_RISE, comp_gone=4) == suggest(110, 1.0, comp_gone=4)         # dört rakip doldu: aynı
    assert suggest(135, QUIET_RISE, market_shift=1.35) < suggest(135, 1.0, market_shift=1.35)  # her gece pahalandı: bu geceye özgü değil
    assert suggest(85, QUIET_RISE) == suggest(85, 1.0) < 100                               # indirime dokunmaz


def test_sold_out_rivals_count_as_evidence_when_few_prices_are_left():
    """Beyoğlu: beş rakip dolup kalan üçü pahalanınca "fiyatınızı koruyun" deniyordu."""
    rng = random.Random(8)
    days = [TODAY + timedelta(days=k) for k in range(40)]
    own = {d: 100 * rng.uniform(0.85, 1.15) for d in days}
    rivals = {j: {d: 100 * rng.uniform(0.75, 1.25) for d in days} for j in range(8)}
    night = days[20]
    for j in rivals:
        if j < 5:
            del rivals[j][night]
        else:
            rivals[j][night] = 150.0
    counted = market_level(own, rivals, night, gone=5)
    ignored = market_level(own, rivals, night, gone=0)
    assert counted.noise < 0.6 * ignored.noise and counted.price > ignored.price
