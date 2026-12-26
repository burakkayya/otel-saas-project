"""Tanıtım sayfasındaki örnek sahneler: kıyı, şehir, vadi ve dağdan birer kurgusal otel.

Harita gerçektir; otel adları, fiyatlar ve etkinlikler uydurmadır ve sayfada "örnek" diye yazar.
Fiyat, panelde olduğu gibi oluşur: rakiplerin ortası, otelin alışılmış fiyat düzeyi, o geceki talep.
Harita resimleri `scripts/build_map.py --ornek` ile önceden üretilip `app/geo/ornek/` altına konur.
"""
from __future__ import annotations

import gzip
import json
import math
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from statistics import median

from app.services import turkey_map

NIGHTS = 14
W, H = 2600, 920  # harita resminin ölçüsü
FX, FY = 1880, 500  # örnek otelin resimdeki yeri: solda başlık için boş alan kalır


@dataclass(frozen=True)
class Scene:
    slug: str
    label: str
    lat: float
    lng: float
    scale: float  # bir enlem derecesi kaç piksel
    rings: tuple[int, int, int]  # km
    hotel: str
    room: str
    level: float  # rakiplerin ortasına göre alışılmış fiyat düzeyi
    own: int  # sıradan bir gecede bugünkü fiyat
    event: str
    names: str  # haritada yazılacak yerler, önem sırasıyla
    rivals: tuple[tuple[str, float, float, int], ...]  # ad, enlem, boylam, sıradan gece fiyatı
    up: bool = False  # kendi fiyatımız noktanın üstünde dursun (altında rakip varsa)


SCENES = {s.slug: s for s in (
    Scene("bodrum", "Bodrum", 37.034, 27.405, 2500, (5, 10, 15), "Nar Bodrum Butik Otel", "Deluxe Deniz Manzaralı", .97, 149, "Yelken yarışı",
          "Bodrum Türkbükü Turgutreis Yalıkavak Gümüşlük Güvercinlik Akyarlar Gölköy Torba Bitez Yalı", (
        ("Kekik Yalıkavak Resort", 37.103, 27.300, 186), ("Nergis Torba Resort", 37.082, 27.470, 170),
        ("Kuytu Bitez Suites", 37.024, 27.352, 158), ("Sakız Turgutreis Suites", 37.006, 27.268, 152), ("Nar Gümüşlük Otel", 37.058, 27.236, 141))),
    Scene("istanbul", "İstanbul", 41.0335, 28.978, 6200, (2, 4, 6), "Kiremit Beyoğlu Otel", "Deluxe Boğaz Manzaralı", 1.02, 182, "Fuar haftası",
          "Üsküdar Beşiktaş Fatih Eyüpsultan Şişli Kadıköy Kâğıthane Gaziosmanpaşa Bayrampaşa Çengelköy Kuzguncuk Bebek Zeytinburnu", (
        ("Lavanta Nişantaşı Suites", 41.0525, 28.994, 224), ("Ihlamur Beşiktaş Otel", 41.0415, 29.012, 198),
        ("Mercan Kadırga Otel", 41.0038, 28.9705, 182), ("Safir Fatih Otel", 41.0195, 28.945, 168), ("Fıstık Kadıköy Otel", 40.9905, 29.027, 156))),
    Scene("kapadokya", "Kapadokya", 38.6431, 34.829, 4000, (4, 8, 12), "Tüf Göreme Mağara Otel", "Deluxe Vadi Manzaralı", .95, 159, "Festival",
          "Nevşehir Avanos Ürgüp Uçhisar Göreme Ortahisar Mustafapaşa Kavak Çökek Nar", (
        ("Kaya Uçhisar Suites", 38.6285, 34.797, 216), ("Bağ Ürgüp Konak", 38.631, 34.912, 178),
        ("Taş Mustafapaşa Konak", 38.588, 34.893, 162), ("Kayısı Ortahisar Otel", 38.6225, 34.862, 149), ("Peri Çavuşin Otel", 38.675, 34.839, 170)), up=True),
    Scene("uludag", "Uludağ", 40.1015, 29.128, 7600, (1, 3, 5), "Köknar Uludağ Otel", "Deluxe Dağ Manzaralı", 1.0, 188, "Kayak yarışı",
          "Bağlı Soğukpınar Kirazlı Bursa Elmaçukur", (
        ("Zirve Uludağ Resort", 40.0895, 29.158, 232), ("Çam Uludağ Otel", 40.1115, 29.146, 205),
        ("Karlı Uludağ Suites", 40.0935, 29.103, 192), ("Ardıç Sarıalan Otel", 40.1295, 29.119, 176), ("Yayla Kirazlı Otel", 40.1175, 29.088, 164))),
)}
DEFAULT = "bodrum"
AYLAR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
GUN = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")
GUNLER = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def _eur(v: float) -> str:
    return f"€{round(v)}"


def _diff(v: int) -> str:
    return f"{'+' if v > 0 else '−' if v < 0 else ''}€{abs(v)}"


def _center(s: Scene) -> tuple[float, float]:
    """Resmin ortası: otel resimde (FX, FY) noktasına düşsün."""
    return s.lat + (FY - H / 2) / s.scale, s.lng - (FX - W / 2) / s.scale / math.cos(math.radians(s.lat))


def draw(s: Scene) -> tuple[bytes, bytes, list[dict]]:
    """Sahnenin gündüz ve gece resmi, yer adları (konumlar otele göre)."""
    lat, lng = _center(s)
    m = turkey_map.window(lat, lng, s.scale, W, H)
    labels = [{"name": n["name"], "x": n["x"] + W // 2 - FX, "y": n["y"] + H // 2 - FY, "rank": n["rank"]} for n in m["labels"]]
    day, night = (gzip.compress(turkey_map.svg(m, style).encode(), 9, mtime=0) for style in ("gun", "cizgi"))
    return day, night, labels


@lru_cache(maxsize=8)
def _drawn(slug: str) -> tuple[bytes, bytes, list[dict]]:
    folder = turkey_map.GEO / "ornek"
    try:
        day, night = ((folder / f"{slug}{kind}.svg.gz").read_bytes() for kind in ("", "-cizgi"))
        return day, night, json.loads((folder / "yerler.json").read_text(encoding="utf-8"))[slug]
    except (OSError, KeyError):  # henüz üretilmemiş sahne: bir kez hesaplanır
        return draw(SCENES[slug])


def picture(slug: str, night: bool = False) -> bytes:
    return _drawn(slug)[1 if night else 0]


def _labels(slug: str, rivals: list[dict], zoom: float, box: tuple[float, float, float, float], frame) -> set[str]:
    """Fiyat etiketlerine değmeyen yer adları; `box` bir fiyat etiketinin noktasına göre kapladığı alan."""
    taken = [(r["x"] * zoom + box[0], r["y"] * zoom + box[1], r["x"] * zoom + box[2], r["y"] * zoom + box[3]) for r in rivals]
    taken.append((-85, -96, 85, 16) if SCENES[slug].up else (-85, -16, 85, 96))
    rank = {n: i for i, n in enumerate(SCENES[slug].names.split())}
    names = sorted(({**n, "x": n["x"] * zoom, "y": n["y"] * zoom} for n in _drawn(slug)[2] if n["name"] in rank), key=lambda n: rank[n["name"]])
    return {n["name"] for n in turkey_map.pick_labels({"labels": names}, taken, 7, frame)}


@lru_cache(maxsize=16)
def scene(slug: str, today: date) -> dict:
    """Sayfanın gösterdiği her şey. `nights[i]["t"]`: ekrandaki alan adı → o gecenin yazısı (JS aynı sözlüğü kullanır)."""
    s = SCENES[slug]
    kx = math.cos(math.radians(s.lat))
    rivals = [{"name": n, "x": round((lng - s.lng) * kx * s.scale), "y": round((s.lat - lat) * s.scale), "base": base,
               "km": math.hypot(lat - s.lat, (lng - s.lng) * kx) * turkey_map.KM_PER_DEG} for n, lat, lng, base in s.rivals]
    ev0, ev1 = 8, 11
    stale = next(i for i in range(2, 7) if (today + timedelta(days=i)).weekday() < 3)  # hafta sonu fiyatı sonraki geceye kalmış
    nights = []
    for i in range(NIGHTS):
        d = today + timedelta(days=i)
        weekend = 1.0 if d.weekday() in (4, 5) else .3 if d.weekday() == 3 else 0.0
        event = 1.0 if ev0 <= i <= ev1 else .35 if i in (ev0 - 1, ev1 + 1) else 0.0
        demand = round(38 + 5 * math.sin(i * .9) + 20 * weekend * (1 - .5 * event) + 44 * event)
        lift = 1 + .08 * weekend + .13 * event
        prices = [round(r["base"] * lift * (1 + .012 * math.sin(i * 1.9 + k * 2.1))) for k, r in enumerate(rivals)]
        mid = median(prices)
        level = round(mid * (s.level - 1))
        push = round(mid * max(-.07, (demand - 46) / 46 * .115))
        suggested = mid + level + push
        own = round(s.own * (1 + .05 * weekend + .02 * event) * (1 + .008 * math.sin(i * 2.7)) * (1.09 if i == stale else 1))
        change = suggested / own - 1
        action = "raise" if change > .05 else "lower" if change < -.05 else "hold"
        why = (f"{s.event} nedeniyle talep çok yüksek." if event == 1 else "Hafta sonu talebi yüksek." if weekend == 1
               else "Talep normalin altında." if action == "lower" else "Rakipleriniz fiyat yükseltti." if action == "raise" else "Talep olağan düzeyde.")
        shown = own if action == "hold" else suggested
        day = f"{d.day} {AYLAR[d.month - 1]}"
        nights.append({"day": d.day, "dow": GUN[d.weekday()], "own": own, "sug": suggested, "q": min(96, demand), "event": event == 1, "action": action, "t": {
            "date": f"{day} {GUNLER[d.weekday()]}", "why": f"{day} gecesi neden {_eur(shown)}?" if action != "hold" else f"{day} gecesi fiyatınız neden uygun?",
            "me": _eur(shown), "own": "" if action == "hold" else _eur(own), "do": "Fiyatınız uygun" if action == "hold" else "Size önerilen",
            "now": f"Şu anki fiyatınız {_eur(own)}.", "reason": why, "median": _eur(mid), "level": _diff(level), "push": _diff(push), "sug": _eur(suggested),
            **{f"r{k}": _eur(p) for k, p in enumerate(prices)}}})
    order = sorted(range(5), key=lambda k: -rivals[k]["base"])
    wide = _labels(slug, rivals, 1, (-86, -66, 86, 10), (-470, -400, 640, 330))
    small = _labels(slug, rivals, .62, (-34, -44, 34, 8), (-165, -190, 165, 190))
    labels = [{**n, "wide": n["name"] in wide, "small": n["name"] in small} for n in _drawn(slug)[2] if n["name"] in wide | small]
    pick = max(range(NIGHTS), key=lambda i: nights[i]["sug"] / nights[i]["own"])
    return {"slug": slug, "label": s.label, "hotel": s.hotel, "room": s.room, "up": s.up, "event": s.event, "event_days": (ev0, ev1), "rivals": rivals, "order": order,
            "median": order[2], "labels": labels, "nights": nights, "pick": pick, "w": W, "h": H, "fx": FX, "fy": FY,
            "rings": [(km, round(km / turkey_map.KM_PER_DEG * s.scale)) for km in s.rings], "top": max(max(n["own"], n["sug"]) for n in nights)}
