"""iCal okuma, adres güvenliği, pazar sıkışıklığı ve parola sıfırlama jetonu."""
from datetime import date, datetime

import httpx
import pytest

from app.security import make_reset_token, read_reset_token
from app.services import ical
from app.services.market import Obs
from app.services.pricing import market_compression, occupancy_adjustment

ICS = """BEGIN:VCALENDAR\r
BEGIN:VEVENT\r
DTSTART;VALUE=DATE:20270105\r
DTEND;VALUE=DATE:20270107\r
SUMMARY:CLOSED - Not\r
  available\r
END:VEVENT\r
BEGIN:VEVENT\r
DTSTART:20270110T140000Z\r
STATUS:CANCELLED\r
END:VEVENT\r
END:VCALENDAR\r
"""


def test_parse_busy_excludes_checkout_day_and_cancelled():
    assert ical.parse_busy(ICS, date(2027, 1, 1)) == {date(2027, 1, 5), date(2027, 1, 6)}


@pytest.mark.parametrize("url", ["http://example.com/a.ics", "https://127.0.0.1/a.ics", "https://10.0.0.5/a.ics",
                                 "https://169.254.169.254/x", "https://localhost/a.ics", "file:///etc/passwd"])
def test_private_and_insecure_urls_are_rejected(url):
    with pytest.raises(ical.IcalError):
        ical.check_url(url)


def test_redirect_to_private_address_is_rejected():
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(302, headers={"location": "https://127.0.0.1/x"})))
    with pytest.raises(ical.IcalError):
        ical.fetch("https://93.184.216.34/a.ics", client)
    ok = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=ICS)))
    assert "VEVENT" in ical.fetch("webcal://93.184.216.34/a.ics", ok)


def test_market_compression_uses_only_active_competitors():
    d = date(2027, 2, 1)

    def obs(price, seen=date(2027, 1, 20)):
        return Obs(price, None, datetime(seen.year, seen.month, seen.day))

    other = date(2027, 2, 2)
    now = {i: {d: obs(None), other: obs(90.0)} for i in (1, 2, 3)}
    now[4] = {d: obs(100.0), other: obs(100.0)}
    now[5] = {d: obs(None, date(2026, 12, 1))}  # eski, fiyatsız: sayılmaz
    assert market_compression(now, [1, 2, 3, 4, 5], date(2027, 1, 21)) == {d: 0.75, other: 0.0}
    assert occupancy_adjustment(None, None, 30, 0.05, 0.05, 0.75)[1] > 0
    assert occupancy_adjustment(None, None, 30, 0.05, 0.05, 0.2) == (0.0, 0.0)


def test_reset_token_is_single_use_and_expires():
    token = make_reset_token(7, "hash-1", now=1000)
    assert read_reset_token(token, lambda _: "hash-1", now=1500) == 7
    assert read_reset_token(token, lambda _: "hash-2", now=1500) is None  # parola değişti
    assert read_reset_token(token, lambda _: "hash-1", now=9999) is None
    assert read_reset_token("bozuk", lambda _: "hash-1") is None
