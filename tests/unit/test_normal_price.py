"""iCal paylaşmayan otelin kuralı: normal fiyatın altına inilmez, yalnız pazar o gece sıkışınca zam istenir."""
import random

import pytest

from app.services import normal_price as np
from app.services.facade import price_sum
from app.services.normal_price import Market, Night, Rule, night, squeeze, unraised
from app.services.pricing import PricingInputs, compute

RAISED = Night(100, 0.4).note()


def ask(own=100.0, move=0.0, typed=None, last=None, average=None, level=100.0, **more):
    known = dict(comp_prices=[90, 100, 110, 120, 130], market_price=level * (1 + move), market_raw=level * (1 + move), market_low=level * (1 + move),
                 market_high=level * (1 + move), own_level=level) if level else dict(comp_prices=[90, 100, 110, 120, 130])
    return compute(PricingInputs(**{**known, **dict(own_price=own, comp_known=8, lead_days=14, normal=Rule(typed, last, average)), **more}))


# ------------------------------------------------------------------ zam payı
def test_quiet_market_asks_for_nothing():
    assert squeeze(Market(move=np.QUIET, known=8)) == 0 == squeeze(Market(move=-0.4, known=8))


@pytest.mark.parametrize("move", [0.15, 0.2, 0.4, 1.0, 1.4])
def test_raise_never_exceeds_what_the_rivals_did(move):
    assert 0 < squeeze(Market(move=move, known=8)) <= move
    assert squeeze(Market(move=move, known=8), 0.6) < squeeze(Market(move=move, known=8), 1.4) + 1e-9 <= move + 1e-6


def test_two_rivals_are_not_a_market():
    assert squeeze(Market(move=0.8, known=2)) == 0


def test_sold_out_rivals_count_as_a_squeeze():
    assert squeeze(Market(move=0.1, extra=3, known=8)) == 0.1 and squeeze(Market(move=0.1, extra=1, known=8)) == 0


# ------------------------------------------------------------------ zamsız fiyatın hatırlanması
def test_the_price_before_our_raise_is_remembered():
    assert unraised(140, RAISED) == (100, True)
    assert unraised(101, RAISED) == (101, False)       # otelci zammı uygulamadı
    assert unraised(80, RAISED) == (80, False)         # kendisi indirdi
    assert unraised(140, Night(100).note()) == (140, False)  # zammı biz istemedik
    assert unraised(140, Night(100, 0.0, raised=True).note()) == (100, True)  # dönmesi istendi, daha dönmedi


def test_lowering_the_normal_price_brings_a_followed_raise_back_down():
    def at(own, typed, last=None):
        return night(own, Rule(typed, last), 80.0, 0.0)

    up = at(80.0, 100.0)                                 # kendi fiyatı normalin altında: yükselt
    assert up.base == 100 and up.note()["was"] == 80
    assert unraised(100, up.note()) == (80, False)       # uyuldu: eski fiyat hatırlanır
    assert unraised(80, up.note()) == (80, False)        # uyulmadı
    assert unraised(130, up.note()) == (130, False)      # otelci sonradan kendisi yükseltti
    same = at(100.0, 100.0, up.note())
    assert same.base == 100 and same.note()["was"] == 80  # normal fiyat aynıysa yerinde kalır
    assert at(100.0, 85.0, same.note()).base == 85
    assert at(100.0, 60.0, same.note()).base == 80       # otelin eski fiyatının altına inmez


def test_whole_period_that_became_dearer_is_not_pulled_back():
    """Komşu geceler de pahalandıysa otelci o dönemin fiyatını yükseltmiştir; eski düşük fiyata dönülmez."""
    assert night(140, Rule(last=RAISED), 138, 0.0).base == 138


def test_busy_night_already_priced_by_the_hotel_is_not_raised_twice():
    n = night(155, Rule(), 100, 0.5)
    assert n.base == 155 and n.rise == 0


# ------------------------------------------------------------------ öneri
def test_squeeze_raises_and_then_returns_to_normal():
    up = ask(move=0.5)
    assert up.rationale["action"] == "raise" and up.price == 150 and up.rationale["scenario"] == "squeeze"
    back = ask(own=150, last=up.rationale["normal"])
    assert back.price == 100 and back.rationale["action"] == "lower" and back.rationale["headline"] == "Pazardaki sıkışma geçti: önceki fiyatınıza dönün"
    told = ask(own=150, typed=100, last=up.rationale["normal"])
    assert told.price == 100 and told.rationale["headline"] == "Pazardaki sıkışma geçti: normal fiyatınıza dönün"
    done = ask(own=100, typed=100, last=told.rationale["normal"])
    assert done.rationale["action"] == "hold" and done.rationale["headline"] == "Pazarda sıkışma yok: normal fiyatınızı koruyun"


def test_cheaper_rivals_never_lower_the_price():
    for move in (-0.1, -0.3, -0.6):
        r = ask(move=move)
        assert r.price == 100 and r.rationale["action"] == "hold"


def test_own_price_under_the_normal_price_is_said_plainly():
    r = ask(own=80, typed=100)
    assert r.price == 100 and r.rationale["scenario"] == "below_normal" and "Ayarlar'dan normal fiyatınızı güncelleyin" in r.rationale["headline"]


def test_market_that_became_dearer_as_a_whole_is_not_a_squeeze():
    r = ask(move=0.3, market_shift=1.3, typed=100)
    assert r.price == 100 and r.rationale["scenario"] == "market_shift" and "%30" in r.rationale["headline"]


def test_wrong_price_is_corrected_in_one_step():
    for own in (10, 1000):
        r = ask(own=own)
        assert r.price == 100 and r.rationale["scenario"] == "wrong_price"


def test_unusual_single_nights_are_only_pointed_out():
    assert ask(own=70).rationale["scenario"] == "below_usual" and ask(own=70).price == 70
    assert ask(own=140).rationale["scenario"] == "above_usual" and ask(own=140).price == 140


def test_nearly_full_hotel_is_not_told_to_go_back():
    r = ask(own=140, last=RAISED, own_occ=0.95)
    assert r.price == 140 and r.rationale["scenario"] == "hold_full"


def test_half_empty_hotel_is_not_asked_for_a_raise():
    """Otelci odalarının yarısından azının dolu olduğunu yazdı: pazar sıkışıkken önce boş odası dolsun."""
    r = ask(move=0.5, typed=100, average=0.3)
    assert r.price == 100 and r.rationale["action"] == "hold" and r.rationale["scenario"] == "half_empty" and "ortalama %30'i dolu" in r.rationale["headline"]
    assert ask(move=0.5, typed=100, average=0.6).price == 150 == ask(move=0.5, typed=100).price
    back = ask(own=150, move=0.5, typed=100, average=0.3, last=Night(100, 0.5, 100).note())
    assert back.price == 100 and back.rationale["headline"].endswith("normal fiyatınıza dönün")


def test_normal_price_wins_over_the_upper_limit():
    assert ask(typed=150, max_price=120).price == 150


def test_unseen_hotel_without_a_normal_price_is_asked_for_it():
    r = ask(own=None, level=None)
    assert r.rationale["scenario"] == "no_normal" and r.rationale["normal"] is None
    assert ask(own=None, level=None, typed=90).price == 90


# ------------------------------------------------------------------ hiçbir koşulda
def test_no_input_at_all_puts_the_suggestion_under_the_normal_price():
    """Rakip, doluluk, strateji, sınır, sezon, talep, önceki öneri ve otelin kendi fiyatı ne olursa olsun."""
    rng = random.Random(5)
    for i in range(6000):
        typed = rng.choice([7.3, 49.99, 100, 100.4, 1500, 12.75]) * rng.uniform(0.8, 1.2)
        level = rng.choice([None, typed * rng.uniform(0.2, 4)])
        market = level * rng.uniform(0.3, 3) if level and rng.random() < 0.9 else None
        own = rng.choice([None, typed * rng.uniform(0.05, 1), typed * rng.uniform(1, 12), typed])
        last = rng.choice([None, Night(typed * rng.uniform(0.3, 2), rng.choice([0, 0.4]), rng.choice([None, typed]), rng.random() < 0.5).note()])
        inp = PricingInputs(
            comp_prices=[typed * rng.uniform(0.1, 3) for _ in range(rng.choice([0, 1, 4, 8]))], own_price=own, own_level=level if market else None, market_price=market,
            market_raw=market and market * rng.uniform(0.7, 1.3), market_low=market and market * 0.8, market_high=market and market * 1.2, market_noise=rng.uniform(0, 0.4),
            market_shift=rng.uniform(0.5, 1.5), comp_gone=rng.randrange(0, 9), comp_known=rng.randrange(0, 9), comp_extra=rng.choice([None, 0, 5]), lead_days=rng.randrange(0, 60),
            own_occ=rng.choice([None, 0, 0.5, 0.9, 1]), comp_occ=rng.choice([None, 0.1, 0.95]), special_night=rng.random() < 0.2, demand_score=rng.uniform(0, 100),
            season_coef=rng.uniform(0.4, 1.8), compression=rng.uniform(0, 1), strategy=rng.choice(["conservative", "balanced", "aggressive"]),
            min_price=rng.choice([None, typed * rng.uniform(0.2, 1.5)]), max_price=rng.choice([None, typed * rng.uniform(0.3, 2)]), room_premium=rng.uniform(1, 2),
            upper_room=rng.choice([None, None, "Suit"]), control=rng.random() < 0.1, normal=Rule(typed, last, rng.choice([None, 0, 0.3, 0.8])))
        r = compute(inp)
        q = r.rationale
        assert r.price >= typed, (i, inp, r.price)
        assert q["action"] != "lower" or r.price >= typed and own > typed, (i, inp)
        assert r.floor <= r.price <= r.ceiling, (i, inp)
        assert q["headline"] and "%0 " not in q["headline"], (i, q["headline"])
        rows = price_sum(q, r.price)
        num = [int(b.replace("€", "").replace(".", "").replace("−", "-").replace("+", "")) for _, b in rows]
        assert sum(num[:-1]) == num[-1], (rows, r.price)


def test_without_a_normal_price_nothing_goes_under_the_hotels_own_price():
    """Normal fiyat yazılmadıysa: önermediğimiz bir fiyat hiçbir zaman indirilmez (üç kat ve üstü, yanlış girilmiş fiyat hariç)."""
    rng = random.Random(6)
    for _ in range(3000):
        level = 100 * rng.uniform(0.6, 1.5)
        r = ask(own=100, move=rng.uniform(-0.7, 1), level=level, market_shift=rng.uniform(0.6, 1.5), own_occ=rng.choice([None, 0.1, 0.9]), lead_days=rng.randrange(0, 60),
                last=rng.choice([None, Night(100).note(), Night(98, 0.3).note()]), strategy=rng.choice(["conservative", "balanced", "aggressive"]))
        assert r.price >= 100 and r.rationale["action"] != "lower"
