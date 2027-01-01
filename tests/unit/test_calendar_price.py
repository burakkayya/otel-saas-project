"""Satışı sayılamayan otelin kuralı (takvimli ya da takvimsiz): indirim iki kanıtla, "normal fiyat" sözü yok."""
import math
import random

import pytest

from app.services import calendar_price as cp
from app.services.calendar_price import Evidence, Plan, own_choice
from app.services.facade import price_sum
from app.services.guest_scores import MIN_PEERS, value_gap
from app.services.market_level import moved
from app.services.pricing import PricingInputs, compute

EMPTY, SOME, BUSY = dict(alike=(0, 25), all=(0, 35)), dict(alike=(4, 25), all=(5, 35)), dict(alike=(22, 25), all=(30, 35))


def ask(own=100.0, move=0.0, level=100.0, seen=EMPTY, lead=14, last=None, gap=None, shift=0.0, full=False, by_type=True, partial=False, **more):
    p = level * (1 + move)
    return compute(PricingInputs(**{**dict(comp_prices=[90, 100, 110, 120, 130], market_price=p, market_raw=p, market_low=p, market_high=p, own_level=level, own_price=own,
                                           comp_known=8, lead_days=lead, evidence=Evidence(full=full, gap=gap, moved=shift, by_type=by_type, partial=partial, last=last, **seen)), **more}))


# ------------------------------------------------------------------ indirim iki kanıt ister
def test_cheap_night_is_followed_only_when_alike_nights_stay_empty():
    r = ask(move=-0.25)
    assert r.rationale["action"] == "lower" and 75 <= r.price < 90 and r.rationale["scenario"] == "dip"
    assert "hiç dolmadı" in r.rationale["headline"] and "%25 altında" in r.rationale["headline"]
    for seen in (SOME, BUSY):
        assert ask(move=-0.25, seen=seen).price >= 100, "dolan otelde rakip ucuzladı diye indirilmez"


def test_empty_calendar_alone_is_not_a_reason_to_lower():
    r = ask()
    assert r.price == 100 and r.rationale["action"] == "hold" and r.rationale["scenario"] == "steady"
    assert ask(gap=0.1).price == 100


def test_market_drop_is_followed_down_to_similar_hotels_and_no_further():
    drop = math.log(0.75)
    dear, cheap = ask(shift=drop, gap=0.2), ask(shift=drop, gap=-0.3)
    assert dear.rationale["scenario"] == "market_down" and 74 <= dear.price < 90
    assert cheap.price == 100 and cheap.rationale["action"] == "hold", "zaten benzerlerinden ucuz olan otel daha da indirilmez"
    assert ask(shift=drop).price == 100, "puan bilinmiyorsa toplu düşüş izlenmez"
    assert ask(shift=drop, gap=0.2, seen=BUSY).price >= 100


def test_dear_hotel_that_never_fills_is_lowered():
    r = ask(gap=0.7)
    assert r.rationale["scenario"] == "dear" and r.price < 95 and "puanı size benzeyen otellerden yaklaşık %70 pahalısınız".lower() in r.rationale["headline"].lower()
    assert ask(gap=0.7, seen=SOME).price == 100


@pytest.mark.parametrize("why", [dict(special_night=True), dict(full=True), dict(seen=dict(alike=(0, 6), all=(0, 9))), dict(partial=True, seen={}), dict(own_occ=0.95)])
def test_no_discount_without_trust(why):
    """Özel gece, dolu gece, üç haftadan kısa izleme, odaların azını gösteren takvim, dolmak üzere olan otel."""
    r = ask(**{**dict(move=-0.3, gap=0.9, shift=-0.3), **why})
    assert r.price >= 100 and r.rationale["action"] == "hold", r.rationale["headline"]


def test_far_night_waits_before_the_full_discount():
    assert ask(move=-0.3, lead=5).price < ask(move=-0.3, lead=58).price < 100


def test_discount_never_goes_under_the_room_cost():
    assert ask(move=-0.3, room_cost=92).price >= 92 > ask(move=-0.3).price


# ------------------------------------------------------------------ zam
def test_type_that_fills_often_asks_for_more():
    r = ask(seen=BUSY)
    assert r.rationale["scenario"] == "often" and 105 <= r.price <= 100 * (1 + cp.RISE_MOST) + 1 and "25 hafta içi gecesinin 22 tanesinde bu oda tipi doldu" in r.rationale["headline"]


def test_squeeze_is_asked_in_full_only_from_a_hotel_that_sometimes_fills():
    assert ask(move=0.5, seen=EMPTY).price < ask(move=0.5, seen=SOME).price <= 151


# ------------------------------------------------------------------ önerilerimiz üst üste binmez
@pytest.mark.parametrize("why", [dict(move=-0.25), dict(gap=0.8), dict(shift=-0.3, gap=0.3), dict(seen=BUSY), dict(move=0.5, seen=SOME)])
def test_following_the_advice_every_day_does_not_ratchet(why):
    first, own, last = ask(**why), 100.0, None
    for _ in range(12):
        r = ask(**{**why, "own": own, "last": last})
        own, last = r.price if r.rationale["action"] != "hold" else own, r.rationale["calendar"]
        assert abs(own / first.price - 1) <= 0.05, (own, first.price)


def test_own_price_is_told_apart_from_our_advice():
    cut, raised = Plan(100, [("dip", -0.2)]).note(), Plan(100, [("squeeze", 0.4)]).note()
    assert own_choice(80, cut) == (100, True) == own_choice(140, raised) and own_choice(100, cut) == (100, False)
    assert own_choice(60, cut) == (60, False) and own_choice(130, cut) == (130, False), "otelcinin kendi değişikliği kendi fiyatıdır"


def test_reason_gone_returns_to_the_own_price():
    last = ask(move=-0.25).rationale["calendar"]
    r = ask(own=80, last=last)
    assert r.price == 100 and r.rationale["scenario"] == "recovered"
    r = ask(own=140, last=Plan(100, [("squeeze", 0.4)]).note())
    assert r.price == 100 and r.rationale["scenario"] == "eased"


# ------------------------------------------------------------------ hiçbir koşulda
def test_random_inputs_stay_explained_and_bounded():
    """İndirim her zaman kanıta dayanır, sınırlıdır; satırlar toplanır; "normal fiyat" sözü geçmez."""
    rng, lowered = random.Random(9), 0
    for i in range(6000):
        watched = rng.choice([0, 5, 21, 25])
        alike = (rng.choice([0, 0, rng.randrange(watched + 1)]), watched)
        seen = dict(alike=alike, all=(alike[0] + rng.randrange(3), watched + 10 if watched else 0))
        why = dict(own=100, level=100 * rng.uniform(0.6, 1.5), move=rng.uniform(-0.6, 1), seen=seen, lead=rng.randrange(0, 60), gap=rng.choice([None, rng.uniform(-0.5, 1.5)]),
                   shift=rng.uniform(-0.5, 0.5), full=rng.random() < 0.1, by_type=rng.random() < 0.5, special_night=rng.random() < 0.1, own_occ=rng.choice([None, 0.1, 0.95]),
                   strategy=rng.choice(["conservative", "balanced", "aggressive"]), min_price=rng.choice([None, 90]), max_price=rng.choice([None, 130]), room_cost=rng.choice([None, 40, 95]))
        r = ask(**why)
        q = r.rationale
        if r.price < 100 and q["scenario"] not in ("wrong_price", "limit_max"):
            lowered += 1
            assert q["action"] == "lower" and seen["all"][1] >= cp.ENOUGH and alike[0] <= cp.MOVED_FULL * alike[1] and not why["full"] and not why["special_night"], (i, why, q["headline"])
            assert why["move"] < 0 or why["level"] < 100 or why["shift"] < 0 or (why["gap"] or 0) > 0.3, (i, why)
            assert r.price >= 100 * (1 - cp.CUT_MOST) - 1, (i, why, r.price)
        assert r.floor <= r.price <= r.ceiling, (i, why)
        text = q["headline"] + q["text"] + str(price_sum(q, r.price))
        assert "ormal fiyat" not in text and "%0 " not in q["headline"], (i, text)
        num = [int(b.replace("€", "").replace(".", "").replace("−", "-").replace("+", "")) for _, b in price_sum(q, r.price)]
        assert sum(num[:-1]) == num[-1], (why, price_sum(q, r.price))
    assert lowered > 200


# ------------------------------------------------------------------ kanıtın kendisi
def test_market_wide_move_is_seen_on_the_same_nights():
    from datetime import date, timedelta

    nights = [date(2027, 5, 1) + timedelta(days=k) for k in range(40)]
    now = {j: {d: 80.0 for d in nights} for j in range(5)}
    was = {j: {d: 100.0 for d in nights} for j in range(5)}
    mine = {d: 100.0 for d in nights}
    assert moved(mine, now, {14: (mine, was)}) == pytest.approx(math.log(0.8), abs=0.02)
    assert moved({d: 80.0 for d in nights}, now, {14: (mine, was)}) == pytest.approx(0, abs=0.02), "otel de aynı kadar indiyse kayma yoktur"
    assert moved(mine, {0: now[0]}, {14: (mine, {0: was[0]})}) == 0 == moved(mine, now, {}), "bir rakip ya da geçmişsiz otel kayma göstermez"


def test_value_gap_compares_with_hotels_of_the_same_score():
    rng = random.Random(1)
    peers = [{"price": 100 * math.exp(0.5 * (r - 8) + 0.2 * (s - 3)) * rng.uniform(0.97, 1.03), "stars": s, "rating": r, "votes": 200} for s in (2, 3, 4) for r in (7, 7.5, 8, 8.5, 9)]
    me = {"price": 100, "stars": 3, "rating": 8, "votes": 200}
    assert abs(value_gap(me, peers)) < 0.08 and value_gap({**me, "price": 150}, peers) == pytest.approx(0.5, abs=0.12)
    assert value_gap({**me, "price": 150, "rating": 9}, peers) < 0.1, "puanı yüksek otelin fiyatı da yüksek olabilir"
    assert value_gap(me, peers[: MIN_PEERS - 1]) is None is value_gap({**me, "rating": None}, peers)


# ------------------------------------------------------------------ takvimi olmayan otel: ortalama doluluk
def told(average, **more):
    pair = cp.from_average(average)
    p = more.get("level", 100.0) * (1 + more.get("move", 0.0))
    e = Evidence(False, pair, pair, more.get("gap"), more.get("shift", 0.0), False, calendar=False, average=average)
    return compute(PricingInputs(comp_prices=[90, 100, 110, 120, 130], market_price=p, market_raw=p, market_low=p, market_high=p, own_level=more.get("level", 100.0),
                                 own_price=100.0, comp_known=8, lead_days=14, evidence=e))


def test_average_answer_stands_in_for_the_calendar():
    assert cp.from_average(0.2) == (0, cp.WINDOW) and cp.from_average(1.0)[0] > cp.from_average(0.8)[0] > cp.from_average(0.5)[0] == 0
    half, full = told(0.4, move=-0.25), told(0.9, move=-0.25)
    assert half.rationale["action"] == "lower" and "ortalama %40'i dolu" in half.rationale["headline"]
    assert full.price >= 100, "çok dolan otelde rakip ucuzladı diye indirilmez"
    assert told(0.95).price > 100 and told(0.95).rationale["scenario"] == "often"


def test_without_the_answer_nothing_is_lowered_and_it_is_asked_for():
    r = told(None, move=-0.3, gap=0.9)
    assert r.price == 100 and r.rationale["scenario"] == "no_average" and "doluluğunuzu girerseniz" in r.rationale["headline"]


def test_hotel_without_a_calendar_is_never_told_about_one():
    rng = random.Random(4)
    for _ in range(2000):
        r = told(rng.choice([None, rng.random()]), move=rng.uniform(-0.6, 1), gap=rng.choice([None, rng.uniform(-0.5, 1.5)]), shift=rng.uniform(-0.5, 0.5))
        text = r.rationale["headline"] + r.rationale["text"] + str(price_sum(r.rationale, r.price))
        assert "takvim" not in text.lower() and "gecesinde" not in text, text
        assert r.price >= 100 * (1 - cp.CUT_MOST) - 1
