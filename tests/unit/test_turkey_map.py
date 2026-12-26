"""Türkiye haritası, iller ve tanıtımdaki örnek yerler."""
import gzip
import json
from datetime import date, timedelta

import pytest

from app.services import regions, samples, turkey_map


def value(text: str) -> int:
    return int(text.replace("€", "").replace(".", "").replace("−", "-").replace("+", ""))


def test_every_province_is_known_and_on_land():
    assert len(regions.ALL_PROVINCES) == 81
    for name, (lat, lng, *_rest) in regions.PROVINCES.items():
        assert turkey_map.covers(lat, lng) and turkey_map.on_land(lat, lng), name


def test_open_sea_and_abroad():
    assert not turkey_map.on_land(36.2, 29.0)
    assert not turkey_map.covers(51.5, -0.1) and not turkey_map.covers(None, None)


@pytest.mark.parametrize("lat,lng", [(37.034, 27.43), (41.03, 28.98), (38.64, 34.83), (40.09, 29.13), (39.93, 32.86), (38.5, 43.38)])
@pytest.mark.parametrize("style", turkey_map.STYLES)
def test_picture_is_a_small_valid_svg(lat, lng, style):
    """Kıyı, büyük şehir, iç bölge, dağ, başkent ve doğu: hepsi çizilir ve hafiftir."""
    from xml.etree import ElementTree

    data = turkey_map.picture(lat, lng, 3000, 1100, 260, style)
    root = ElementTree.fromstring(gzip.decompress(data))
    assert root.tag.endswith("svg") and len(data) < 60_000


@pytest.mark.parametrize("slug", samples.SCENES)
def test_sample_scene_is_ready_and_adds_up(slug):
    """Örnek yerlerin resmi önceden üretilmiştir; toplama satırları haftanın her gününde tutar."""
    for kind in ("", "-cizgi"):
        assert (turkey_map.GEO / "ornek" / f"{slug}{kind}.svg.gz").exists()
    assert slug in json.loads((turkey_map.GEO / "ornek" / "yerler.json").read_text(encoding="utf-8"))
    for k in range(7):
        s = samples.scene(slug, date(2026, 12, 21) + timedelta(days=k))
        assert len(s["nights"]) == samples.NIGHTS and len(s["rivals"]) == 5
        assert any(n["action"] == "raise" for n in s["nights"]) and any(n["action"] == "hold" for n in s["nights"])
        for n in s["nights"]:
            t = n["t"]
            assert value(t["median"]) + value(t["level"]) + value(t["push"]) == value(t["sug"]), (slug, k, t)


def test_landing_places_work_without_javascript(client):
    for slug, scene in samples.SCENES.items():
        html = client.get("/", params={"yer": slug, "gece": 2}).text
        assert f"/harita/{slug}.svg" in html and scene.rivals[0][0] in html
        r = client.get(f"/harita/{slug}.svg")
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and "<svg" in r.text
    assert client.get("/", params={"yer": "yok", "gece": 99}).status_code == 200
    assert client.get("/harita/yok.svg").status_code == 404
    assert "<svg" in client.get("/harita/ulke.svg").text


def test_hotel_map_is_private_and_checked(client, hotel_browser):
    r = hotel_browser.get("/panel/harita.svg?tur=gun&olcek=4000")
    assert r.status_code == 200 and "private" in r.headers["cache-control"]
    assert hotel_browser.get("/panel/harita.svg?tur=baska").status_code == 404
    assert hotel_browser.get("/panel/harita.svg?olcek=9999999").status_code == 422
