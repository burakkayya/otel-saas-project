"""Bugün ekranı: gece metinleri ve toplama tablosu."""
from datetime import date, timedelta
from types import SimpleNamespace as NS

import pytest

from app.services import facade

TODAY = date(2027, 1, 2)


def value(text: str) -> int:
    return int(text.replace("€", "").replace(".", "").replace("−", "-").replace("+", ""))


@pytest.mark.parametrize("median,anchor,adj,price,extra", [
    (166, 150.4, {"demand": 4.2, "pace": -1.1}, 165, {}),
    (119.6, 63.7, {"demand": -9, "occupancy": -2, "season": -6}, 52, {"season_coef": 0.7}),
    (200, 200, {}, 200, {}),
    (200.4, 200.9, {"season": .3}, 203, {}),
    (1240, 980, {"compression": 5}, 900, {"clamped": "ceiling"}),
    (90, 40, {"demand": -5}, 60, {"clamped": "floor"}),
])
def test_sum_rows_add_up(median, anchor, adj, price, extra):
    """Ekrandaki satırlar yuvarlanmış halleriyle önerilen fiyata tam ulaşır."""
    rows = facade.price_sum({"comp_median": median, "anchor_price": anchor, "adjustments_pct": adj, **extra}, price)
    assert rows[0][0] == "Rakiplerinizin ortası" and rows[-1] == ["Önerilen fiyat", facade.eur(price)]
    assert sum(value(v) for _, v in rows[:-1]) == price
    assert all(value(v) != 0 for _, v in rows)


def test_sum_without_rival_prices_shows_only_the_result():
    assert facade.price_sum({}, 80) == [["Önerilen fiyat", "€80"]]
    assert facade.price_sum(None, 80) == [["Önerilen fiyat", "€80"]]


def row(i=0, own=100, suggested=120, action="raise", room=1, category="standard"):
    change = round((suggested / own - 1) * 100, 1) if own else None
    return {"id": 10 + i, "room_type": NS(id=room, category=category, raw_name=f"Oda {room}"), "date": TODAY + timedelta(days=i), "own": own,
            "suggested": suggested, "action": action, "change": change, "headline": "Talep yüksek", "confidence": "high", "outcome": None, "rationale": {}}


def test_night_says_what_to_do():
    n = facade.night(row(), TODAY)
    assert n["h"] == "Bu gece fiyatınızı yükseltin" and n["p"] == "€120" and n["n"] == "Şu an €100" and n["c"] == "hot"
    n = facade.night(row(1, 100, 110), TODAY)
    assert n["h"] == "3 Ocak Pazar: fiyatınızı yükseltin" and n["c"] == "raise" and n["d"] == "3 Paz"
    n = facade.night(row(2, 100, 101, "hold"), TODAY)
    assert n["p"] == "€100" and n["c"] == "" and n["n"] == "Önerimiz €101, fark küçük"
    n = facade.night(row(0, None, 90, "none"), TODAY)
    assert n["c"] == "shut" and n["h"] == "Bu gece için önerilen fiyat" and "Satışta görünmüyor" in n["n"]


def test_title_counts_the_first_two_weeks():
    rows = [row(i, action="raise" if i < 3 else "hold") for i in range(30)]
    assert facade.title(rows) == "14 gecenin 3 tanesinde fiyat değişmeli"
    assert facade.title([row(i, action="hold") for i in range(14)]) == "Önümüzdeki 14 gecede fiyatınız uygun"
    assert "hepsinde" in facade.title([row(i) for i in range(14)])
    assert "gözlenmedi" in facade.title([row(i, own=None, action="none") for i in range(14)])


def test_rooms_start_tonight_and_main_room_comes_first():
    main = row(0, room=2, category="deluxe")
    rows = [row(0), row(1), main, row(1, room=2, category="deluxe"), row(1, room=3, category="suite")]
    rooms = facade.build(rows, main)
    assert [r["name"] for r in rooms] == ["Oda 2", "Oda 1"]
    assert facade.build(rows, None) == []


def test_first_open_night_is_shown_when_tonight_is_gone():
    rows = [row(1), row(2)]
    [room] = facade.build(rows, rows[0], rows[0]["date"] - timedelta(days=1))
    assert len(room["nights"]) == 2 and not room["nights"][0]["h"].startswith("Bu gece")


def test_price_sum_shows_the_room_gap_on_its_own_line():
    r = {"comp_median": 92, "anchor_price": 294, "market_target": 294, "target_price": 269, "own_price": 298, "adjustments_pct": {}, "season_coef": 1.0, "room": {"ratio": 2.1}}
    rows = facade.price_sum(r, 269)
    assert rows[1:3] == [["Sizin alışılmış fiyat düzeyiniz", "+€48"], ["Bu odanın farkı", "+€154"]] and rows[-1] == ["Önerilen fiyat", "€269"]
