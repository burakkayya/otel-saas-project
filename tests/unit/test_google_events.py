"""Şehrin etkinlikleri: Google araması yanıtlarından okuma. Metinler 30.12.2026'da alınan gerçek yanıtlardan."""
from datetime import date, timedelta

import httpx
import pytest

from app.services import own_sales
from app.services.providers import google_events as ge
from app.services.providers.base import ProviderError
from app.services.providers.live import SerpBudget

TODAY = date(2026, 12, 30)
ANTALYA = ["Antalya", "Belek", "Side"]


@pytest.mark.parametrize("value, first, last", [
    ("Jan 16", date(2027, 1, 16), date(2027, 1, 16)),
    ("Sat, Jan 2, 21:00", date(2027, 1, 2), date(2027, 1, 2)),
    ("23 Oca", date(2027, 1, 23), date(2027, 1, 23)),
    ("Dec 31", date(2026, 12, 31), date(2026, 12, 31)),
    ("Jan 30 – Feb 2", date(2027, 1, 30), date(2027, 2, 2)),
    ("Dec 30 - Jan 2", date(2026, 12, 30), date(2027, 1, 2)),
    ("Jan 16 – 18", date(2027, 1, 16), date(2027, 1, 18)),
    ({"start_date": "Feb 3", "when": None}, date(2027, 2, 3), date(2027, 2, 3)),
])
def test_box_dates_without_a_year(value, first, last):
    assert ge.box_dates(value, TODAY) == (first, last)


@pytest.mark.parametrize("value", ["Cmt 21", "", None, {"start_date": "", "when": None}, "Feb 31"])
def test_unreadable_box_date_is_skipped(value):
    assert ge.box_dates(value, TODAY) is None


@pytest.mark.parametrize("title, snippet, expected", [
    ("Antalya fuar, kongre ve etkinlik takvimi 2027", "Duyurulan tarihlere göre 12–15 Ocak ANFAŞ Food Product ve Hotel Equipment fuarları, 20–22 Nisan Routes Europe 2027",
     [("ANFAŞ Food Product ve Hotel Equipment fuarları", date(2027, 1, 12), date(2027, 1, 15))]),
    ("Yaklaşan Kongre, Seminer ve Antalya Fuarları", "Nisan 2027 kongre ve fuarları ; 13. Ulusal Endokrin Cerrahi Kongresi 2027. 1 Nisan 2027 – 4 Nisan 2027. Xanadu Resort",
     [("13. Ulusal Endokrin Cerrahi Kongresi", date(2027, 4, 1), date(2027, 4, 4))]),
    ("Antalya Fuar Takvimi 2027: Tarihler", "Mayıs 2027 ; 5-7 Mayıs, Electrolighting Fuarı Antalya, Pine Beach (Belek) ; 6-9 Mayıs, Camp & Nature Kamp, Karavan ve Doğa Sporları Fuarı, Cam Piramit",
     [("Electrolighting Fuarı Antalya", date(2027, 5, 5), date(2027, 5, 7)), ("Camp & Nature Kamp, Karavan ve Doğa Sporları Fuarı", date(2027, 5, 6), date(2027, 5, 9))]),
    ("Side Hamsi Festivali", "9. Side Hamsi Festivali · 11.02.2027 - 13.02.2027 ; başka", [("9. Side Hamsi Festivali", date(2027, 2, 11), date(2027, 2, 13))]),
])
def test_fairs_are_read_from_page_texts(title, snippet, expected):
    assert ge.read_page(title, snippet, ANTALYA) == expected


@pytest.mark.parametrize("title, snippet", [
    ("TOBB 2027 fuar takvimi", "18, 29.01.2027, 31.01.2027, Organic & Pure Expo ; 6 - 9 Ocak 2027, Berlin Mobilya Fuarı"),  # ülke geneli liste
    ("Antalya festivalleri", "Side Bale Festivali 1-4 Mart 2027. Tahmini tarih"),                                               # kesinleşmemiş
    ("Antalya fuarları", "8–11 Nisan, Auto World Expo"),                                                                      # yılı yok
    ("Antalya'nın renkli dünyası: 2027 Festival ve Etkinlik", "Tarih: 26-27 Haziran 2027 Yer: Side"),                            # adı yok
    ("Antalya alışveriş festivali 2027", "13 Kasım – 31 Aralık 2027 tarihlerinde"),                                             # kampanya
    ("ANFAŞ Expo Center — Antalya'nın Ticaret ve Etkinlik Merkezi", "12 Ocak – 15 Ocak 2027. ANFAS FOOD PRODUCT."),              # mekânın adı
])
def test_doubtful_texts_are_not_events(title, snippet):
    assert ge.read_page(title, snippet, ANTALYA) == []


def client(pages=None, box=None, calls=None, status=200, budget=None):
    def handler(req):
        q = req.url.params["q"]
        if calls is not None:
            calls.append(q)
        return httpx.Response(status, json={"events_results": box or []} if q.startswith("events in") else {"organic_results": pages or []})
    return ge.GoogleEventsClient("K", budget or SerpBudget(None, 240), client=httpx.Client(transport=httpx.MockTransport(handler)), retries=0)


def test_three_queries_for_a_province_and_one_row_for_one_event():
    day, calls = date.today() + timedelta(days=20), []
    when = f"{day:%b} {day.day}"
    box = [{"title": "Language Exchange Night", "date": when, "address": ["Kaleiçi", "Antalya, Türkiye"]},
           {"title": "Sertab Erener Konseri", "date": when, "address": ["Side Antik Tiyatro", "Side, Türkiye"]},
           {"title": "Oda Orkestrası Konseri", "date": when, "address": ["Kültür Merkezi", "Antalya, Türkiye"]},
           {"title": "Antalyaspor – Boluspor", "date": when, "address": ["Antalya Stadyumu", "Antalya, Türkiye"]}]
    out = client(box=box, calls=calls).events("Antalya", date.today(), date.today() + timedelta(days=60))
    assert len(calls) == 3 and calls[2].startswith("Antalya fuar festival")
    assert [(e.name, e.impact, e.district) for e in out] == [("Sertab Erener Konseri", ge.BIG, "Side"), ("Oda Orkestrası Konseri", ge.SMALL, None), ("Antalyaspor – Boluspor", ge.SMALL, None)]


def test_events_found_on_the_web_cannot_block_a_discount_alone():
    assert max(ge.BIG, ge.SMALL) < own_sales.SPECIAL_EVENT


def test_queries_stop_before_the_monthly_allowance_runs_out():
    calls = []
    with pytest.raises(ProviderError):
        client(calls=calls, budget=SerpBudget(None, 22)).events("Antalya", date.today(), date.today())
    assert calls == []
