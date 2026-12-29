"""Öneri kararları: pazar düzeyi, belirsizlik, mantık korumaları ve gerçek fiyatlarla gerileme testi."""
import json
import statistics as st
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services.market import Obs
from app.services.market_level import market_level, weighted_median
from app.services.pricing import (
    CLOSED_RUN,
    STEP_DOWN,
    STEP_UP,
    PricingInputs,
    closed_nights,
    compute,
    market_compression,
    settle,
    unusual_gone,
)

D0 = date(2027, 1, 4)
NIGHTS = [D0 + timedelta(days=i) for i in range(40)]
TONIGHT = NIGHTS[20]


def flat(price, **changes):
    out = dict.fromkeys(NIGHTS, float(price))
    out.update({NIGHTS[int(k[1:])]: v for k, v in changes.items()})
    return out


# --------------------------------------------------------------------------- pazar düzeyi
def test_market_level_keeps_the_hotels_usual_position():
    lvl = market_level(flat(60), {1: flat(100), 2: flat(200), 3: flat(40)}, TONIGHT)
    assert lvl.price == 60 and lvl.own_level == 60 and lvl.rivals == 3


def test_missing_cheap_rival_does_not_look_like_a_price_rise():
    """Eski yöntem: ucuz rakip listeden düşünce ortanca yükseliyor, motor 'zam' diyordu."""
    cheap = {d: p for d, p in flat(40).items() if d != TONIGHT}
    lvl = market_level(flat(60), {1: flat(100), 2: flat(200), 3: cheap}, TONIGHT)
    assert lvl.price == 60


def test_market_level_follows_rivals_but_cautiously_when_few():
    rivals = {i: flat(100, n20=140) for i in range(1, 9)}
    many = market_level(flat(60), rivals, TONIGHT)
    few = market_level(flat(60), {k: rivals[k] for k in (1, 2)}, TONIGHT)
    assert 60 < few.price < many.price < 60 * 1.4


def test_one_rival_spike_is_ignored_and_own_typo_does_not_confirm_itself():
    rivals = {1: flat(100), 2: flat(90), 3: flat(80), 4: flat(70, n20=700)}
    assert market_level(flat(60), rivals, TONIGHT).price == 60
    assert market_level(flat(60, n20=600), rivals, TONIGHT).price == 60


def test_market_level_needs_evidence():
    assert market_level({}, {1: flat(100), 2: flat(90)}, TONIGHT) is None
    assert market_level(flat(60), {1: flat(100)}, TONIGHT) is None
    short = {d: 100.0 for d in NIGHTS[19:22]}
    assert market_level(flat(60), {1: short, 2: short}, TONIGHT) is None


def test_weighted_median():
    assert weighted_median([(1, 1), (2, 1), (3, 1)]) == 2
    assert weighted_median([(1, 1), (3, 1)]) == 2
    assert weighted_median([(1, 5), (3, 1)]) == 1


# --------------------------------------------------------------------------- karar mantığı
def price(**kw):
    base = dict(comp_prices=[90, 95, 100, 105, 110], market_price=100, own_level=100, market_noise=0.02,
                own_price=100, lead_days=10)
    return compute(PricingInputs(**{**base, **kw})).rationale | {"price": compute(PricingInputs(**{**base, **kw})).price}


def test_ordinary_night_is_left_alone():
    r = price()
    assert r["price"] == 100 and r["action"] == "hold"


def test_small_gap_inside_market_noise_is_not_a_reason_to_change():
    assert price(own_price=95, market_noise=0.06)["action"] == "hold"
    assert price(own_price=85, market_noise=0.02)["action"] == "raise"


def test_clear_mispricing_is_corrected_in_the_right_direction():
    cheap, dear = price(own_price=85), price(own_price=115)
    assert cheap["action"] == "raise" and cheap["price"] >= 98
    assert dear["action"] == "lower" and dear["price"] <= 102


def test_nearly_full_hotel_is_never_told_to_cut():
    r = price(own_price=120, own_occ=0.9)
    assert r["price"] == 120 and r["scenario"] == "hold_full" and "%90" in r["headline"]
    assert price(own_price=120, own_occ=0.5)["action"] == "lower"


def test_empty_hotel_is_not_told_to_raise_in_the_last_days():
    for occ in (0.2, 0.5):
        r = price(own_price=88, own_occ=occ, lead_days=1)
        assert r["price"] == 88 and r["scenario"] == "hold_empty"
    assert price(own_price=88, own_occ=0.8, lead_days=1)["action"] == "raise"
    assert price(own_price=88, own_occ=0.2, lead_days=15)["action"] == "raise"


def test_special_night_price_is_protected():
    r = price(own_price=160, special_night=True)
    assert r["price"] == 160 and r["scenario"] == "hold_special"
    assert price(own_price=160, special_night=True, own_occ=0.1)["action"] == "lower"  # boş olduğu biliniyorsa
    assert price(own_price=80, special_night=True)["action"] == "raise"


def test_far_nights_get_a_smaller_cut_than_near_ones():
    near, far = price(own_price=112, lead_days=7), price(own_price=112, lead_days=60)
    assert near["price"] < far["price"] < 112


def test_single_step_is_bounded():
    assert price(own_price=240, comp_prices=[90, 100, 110, 120])["price"] == round(240 * (1 - STEP_DOWN))
    assert price(own_price=70, lead_days=2, comp_prices=[90, 100, 110, 120])["price"] == round(70 * (1 + STEP_UP))  # son dakika indirimi olabilir
    assert price(own_price=70, comp_prices=[90, 100, 110, 120])["price"] >= 95  # otelin kendi alışılmış fiyatına dönüş adıma bölünmez


@pytest.mark.parametrize("typed", [10, 45, 1000])
def test_mistyped_price_is_named_and_corrected_at_once(typed):
    r = price(own_price=typed, lead_days=2)
    assert 95 <= r["price"] <= 105 and r["headline"] == f"Bu gecenin fiyatını kontrol edin: €{typed}, alışılmış fiyatınız €100"
    jump = price(own_price=100, market_price=230, market_raw=260, comp_prices=[200, 230, 260])
    assert jump["scenario"] == "busy"  # pazar gerçekten sıçradıysa fiyat yanlış sayılmaz


def test_price_between_the_cautious_and_the_full_estimate_is_kept():
    r = price(own_price=155, market_price=148, market_raw=160, comp_prices=[150, 160, 160, 170])
    assert r["price"] == 155 and r["action"] == "hold"


def test_strategy_changes_how_far_the_market_is_followed():
    out = [price(strategy=s, market_price=140, market_raw=150, comp_prices=[140, 150, 150, 160])["price"] for s in ("conservative", "balanced", "aggressive")]
    assert out[0] < out[1] < out[2]


def test_rivals_that_never_sell_saturdays_do_not_make_saturday_busy():
    usual = {D0 + timedelta(days=k): (5 if (D0 + timedelta(days=k)).weekday() == 5 else 0, 8) for k in range(40)}
    saturday = next(d for d in usual if d.weekday() == 5)
    assert unusual_gone(usual, saturday) == 0
    assert unusual_gone({**usual, saturday: (8, 8)}, saturday) == 3 and unusual_gone({**usual, D0: (6, 8)}, D0) == 6


@pytest.mark.parametrize("field,values", [
    ("market_price", (80, 90, 100, 110, 120)),
    ("demand_score", (10, 30, 50, 70, 95)),
    ("own_occ", (0.45, 0.55, 0.65, 0.75, 0.84)),
    ("compression", (0.0, 0.5, 0.7, 0.9)),
])
def test_stronger_signal_never_lowers_the_price(field, values):
    extra = {"comp_occ": 0.6, "expected_occ": 0.6} if field == "own_occ" else {}
    out = [price(**{field: v}, **extra)["price"] for v in values]
    assert out == sorted(out) and out[-1] > out[0]


@pytest.mark.parametrize("own", [50, 70, 85, 95, 100, 105, 115, 140, 200])
@pytest.mark.parametrize("market", [70, 100, 130])
@pytest.mark.parametrize("noise", [0.015, 0.05, 0.2])
def test_suggestion_stays_between_current_price_and_the_calculated_one(own, market, noise):
    r = price(own_price=own, market_price=market, market_noise=noise)
    lo, hi = sorted((own, r["target_price"]))
    assert lo - 1 <= r["price"] <= hi + 1
    move = market / 100 - 1  # sınır, pazarın alışılmışa göre hareketiyle birlikte açılır
    if r["guard"] == "wrong":  # alışılmışın yarısı: yanlış girilmiş sayılır, doğrudan hesaba gidilir
        assert own <= 50
        return
    assert own * (1 - max(STEP_DOWN, -move / 2)) - 1 <= r["price"] <= own * (1 + max(STEP_UP, move, 100 / own - 1)) + 1  # kendi alışılmış fiyatına (100) tek adımda döner
    head = r["headline"]
    if r["action"] == "raise":
        assert "yüksek:" not in head and "altında" not in head and "gerisindesiniz" not in head
    if r["action"] == "lower":
        assert "düşük:" not in head and "üzerinde" not in head and "hızlı doluyorsunuz" not in head


def test_settle_without_current_price_returns_the_calculation():
    assert settle(88.0, None, 0.1, 5, None) == (88.0, None)


# --------------------------------------------------------------------------- sıkışma: kapalı otel dolu sayılmaz
def obs(prices):
    at = datetime(2027, 1, 4, 6, tzinfo=timezone.utc)
    return {d: Obs(p, None, at) for d, p in prices.items()}


def test_long_unpriced_run_is_a_closed_hotel_not_a_full_one():
    closed = obs({d: (50.0 if i < 5 else None) for i, d in enumerate(NIGHTS)})
    assert len(closed_nights(closed)) == 35 and CLOSED_RUN == 10
    busy = obs({d: (None if d == TONIGHT else 50.0) for d in NIGHTS})
    assert closed_nights(busy) == set()
    now = {1: closed, 2: closed, 3: busy, 4: busy, 5: busy, 6: busy}
    squeeze = market_compression(now, list(now), D0)
    assert squeeze[TONIGHT] == 1.0 and squeeze[NIGHTS[22]] == 0.0  # kapalı iki otel hiçbir geceyi "dolu" göstermez


# --------------------------------------------------------------------------- gerçek fiyatlar
@pytest.fixture(scope="module")
def real():
    raw = json.loads((Path(__file__).parents[1] / "fixtures" / "gercek_fiyatlar_2026-12-28.json").read_text(encoding="utf-8"))
    first = date.fromisoformat(raw["ilk_gece"])
    return [{first + timedelta(days=i): float(p) for i, p in enumerate(h["fiyatlar"]) if p} for h in raw["oteller"]]


def rivals_of(real, i):
    """Fiyat düzeyi en yakın 8 otel."""
    mid = [st.median(h.values()) for h in real]
    order = sorted((j for j in range(len(real)) if j != i), key=lambda j: abs(mid[j] / mid[i] - 1))
    return {j: real[j] for j in order[:8]}


def decide(own, rivals, night):
    lvl = market_level(own, rivals, night)
    comps = [p[night] for p in rivals.values() if night in p]
    return compute(PricingInputs(comp_prices=comps, market_price=lvl.price, market_noise=lvl.noise, own_level=lvl.own_level,
                                 own_price=own[night], lead_days=(night - date(2026, 12, 28)).days)).rationale


def test_real_prices_market_level_is_close(real):
    """Bir otelin fiyatını yalnız rakiplerinden bulma: ortalama sapma %5'in altında kalmalı (eski yöntem %8)."""
    err = []
    for i, own in enumerate(real):
        for d in own:
            lvl = market_level(own, rivals_of(real, i), d)
            if lvl:
                err.append(abs(lvl.price / own[d] - 1))
    assert len(err) > 600 and st.mean(err) < 0.05


def test_real_prices_are_mostly_left_alone_and_errors_are_found(real):
    held, total, cheap, dear, wrong, tried = 0, 0, 0, 0, 0, 0
    for i, own in enumerate(real):
        rivals = rivals_of(real, i)
        ordinary = [d for d in own if d > date(2027, 1, 3) and market_level(own, rivals, d)]
        for d in ordinary:
            total += 1
            held += decide(own, rivals, d)["action"] == "hold"
        for d in ordinary[::7]:
            tried += 1
            up, down = decide({**own, d: own[d] * 0.85}, rivals, d)["action"], decide({**own, d: own[d] * 1.15}, rivals, d)["action"]
            cheap += up == "raise"
            dear += down == "lower"
            wrong += (up == "lower") + (down == "raise")
    assert held / total > 0.80  # gerçek otellerin sıradan geceleri çoğunlukla yerinde
    assert cheap / tried > 0.85 and dear / tried > 0.80  # %15 yanlış fiyat bulunur
    assert wrong <= tried * 0.02


def test_step_limit_opens_with_the_market_on_any_day():
    """Gerçek 30 Aralık: rakipler alışılmışın %102 üstünde, geceye bir gün var. %25 sınırı 115 €'luk hesabı 82 €'da bırakıyordu."""
    r = price(own_price=66, own_level=57, market_price=115, market_noise=0.2, lead_days=1, comp_prices=[106, 126, 152, 171, 217], comp_gone=2)
    assert r["price"] >= 110 and r["headline"].startswith("Yoğun gece") and r["busy"]
    calm = price(own_price=66, own_level=100, market_price=115, market_noise=0.02, lead_days=2)
    assert calm["price"] <= round(66 * (1 + STEP_UP))  # pazar oynamadıysa (otel yalnız ucuz kalmışsa) adım adım gidilir
    drop = price(own_price=100, own_level=100, market_price=50, market_noise=0.05, comp_prices=[45, 50, 50, 55])
    assert round(100 * (1 - STEP_DOWN)) > drop["price"] >= 74  # pazar yarıya indiyse indirim de açılır, ama yarısı kadar


def test_two_moving_rivals_do_not_open_the_limit():
    r = price(own_price=66, own_level=57, market_price=115, market_noise=0.2, comp_prices=[180, 200])
    assert r["price"] <= round(66 * (1 + STEP_UP)) and not r["busy"]
    assert price(own_price=66, own_level=57, market_price=115, market_noise=0.2, comp_prices=[180, 200], comp_gone=4)["price"] > 100


def test_empty_hotel_may_raise_on_a_busy_night():
    quiet = dict(own_price=66, own_level=57, own_occ=0.3, lead_days=1, market_noise=0.05)
    assert price(**quiet, market_price=66)["action"] == "hold"
    assert price(**quiet, market_price=115)["action"] == "raise"  # rakipler iki katına çıktıysa boş oda da satılır


def test_level_when_every_rival_is_sold_out():
    nights = [date(2027, 1, 1) + timedelta(days=k) for k in range(-20, 21)]
    own, night = {d: 100.0 for d in nights}, nights[20]
    rivals = {j: {d: 80.0 for d in nights if d != night} for j in range(5)}
    assert market_level(own, rivals, night) is None
    full = market_level(own, rivals, night, gone=5)
    assert 128 <= full.price <= 138 and full.rivals == 0
    r = price(own_price=100, own_level=100, market_price=full.price, market_noise=full.noise, comp_prices=[], comp_gone=5)
    assert 120 <= r["price"] <= 135 and r["headline"] == "Yoğun gece: 5 rakibin 5 tanesi satışta görünmüyor"
    two = {0: {**rivals[0], night: 160.0}, 1: {**rivals[1], night: 160.0}, **{j: rivals[j] for j in (2, 3, 4)}}
    assert market_level(own, two, night, gone=3).price > market_level(own, two, night).price  # dolanlar zammı doğrular
    cheap = {0: {**rivals[0], night: 40.0}, 1: {**rivals[1], night: 40.0}, **{j: rivals[j] for j in (2, 3, 4)}}
    assert 100 >= market_level(own, cheap, night, gone=3).price > market_level(own, cheap, night).price  # üçü dolmuşken kalan ikisinin ucuzlaması indirtmez


def test_price_is_judged_against_what_the_guest_can_still_book():
    """Gerçek 31 Aralık: 5 yıldızlı komşu 180 €, 3 yıldızlı komşu 306 €, diğer beşi dolu. Öneri, 5 yıldızlının fiyatını geçmemeli."""
    own = {d: p for d, p in flat(57).items() if d != TONIGHT}
    left = {1: flat(65, n20=180), 2: flat(61, n20=306)}
    lvl = market_level(own, left, TONIGHT, gone=5)
    assert 130 <= lvl.price <= 175
    # otelin olağan yeri korunur: 65 €'luk otelin 57 €'luk rakibi, o 180 €'yken 158 €'dan fazla etmez
    assert lvl.price <= 180 * 57 / 65 * 1.1
    # olağan gecede kural çalışmaz: tek ucuz rakip bütün fiyatı aşağı çekmez
    calm = {1: flat(65, n20=66), 2: flat(61, n20=75), 3: flat(80, n20=84), 4: flat(50, n20=50)}
    assert market_level(own, calm, TONIGHT).price >= 57
