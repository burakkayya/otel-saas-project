"""Senaryo sınaması: her durumun doğru fiyatı baştan yazılıdır, öneri gerçek yoldan (veritabanı → generate_for_hotel) alınır.

Oteller takvimsizdir; kural: normal fiyatın altına inilmez, yalnız pazar o gece sıkışınca zam istenir (normal_price).
Otelin olağan fiyatı 100 €'dur, sekiz rakibi 72-150 € arasındadır, hafta sonu herkes %10 pahalıdır. Fiyatlar canlıdaki gibi birkaç haftadır
okunmuştur; kalan oda sayısı bilinmez. Yeni bir yanlış öneri görülünce önce buraya senaryosu eklenir, sonra motor düzeltilir.
"""
from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models as M
from app.db import Base
from app.services import ical, pricing

T = date(2027, 2, 10)  # çarşamba
LEVELS = [72, 80, 88, 95, 105, 112, 125, 150]
ENGINE = create_engine("sqlite:///:memory:")
Base.metadata.create_all(ENGINE)
LOOKS = (56, 42, 28, 14, 7, 0)  # fiyatların okunduğu günler (kaç gün önce)
ANY = ("raise", "lower", "hold", "set")


def N(k: int) -> date:
    return T + timedelta(days=k)


def we(d: date) -> float:
    return 1.10 if d.weekday() in (4, 5) else 1.0


@dataclass
class S:
    name: str
    group: str
    right: float | None                     # doğru fiyat; None: yalnız fiil denetlenir
    acts: tuple = ANY
    night: int = 13                         # salı
    own: Callable | None = None             # f(gece, görüldüğü gün) → fiyat ya da None
    rival: Callable | None = None           # f(rakip, gece, görüldüğü gün) → çarpan ya da None
    levels: list = field(default_factory=lambda: list(LEVELS))
    occ: Callable | None = None
    demand: dict = field(default_factory=dict)  # gece → (skor, tatil, etkinlik)
    st: dict = field(default_factory=dict)
    rooms: dict = field(default_factory=dict)   # ek oda → f(gece, görüldüğü gün) ya da haftalık okumadaki oranı
    room: str = ""                          # hangi oda denetlenir
    normal: dict = field(default_factory=dict)  # oda → otelcinin yazdığı normal fiyat
    last: dict | None = None                # o gecenin önceki önerisinde saklanan not (önceki zam)
    history: bool = True
    noise: float = 0.02
    base: float = 100.0
    today: date = T
    tol: tuple = (0.08, 0.20)               # iyi ve kabul edilebilir sapma


def suggest(s: S, seed: int = 0, days: int | None = None, own_now: dict | None = None, was: dict | None = None, notes: dict | None = None) -> dict:
    """Bütün gecelerin önerisi. Ardışık gün sınaması için: own_now gece → otelin bugünkü fiyatı, was gün → o gün görülen kendi fiyatları, notes gece → önceki önerinin notu."""
    db = Session(ENGINE, autoflush=False)
    try:
        def hotel(i):
            h = M.Hotel(source_id=f"s{i}", name=f"Otel {i}", province="İzmir", district="Çeşme", lat=38.3, lng=26.3 + i / 1000)
            db.add(h)
            db.flush()
            return h
        own = hotel(0)
        db.add(M.HotelSettings(hotel_id=own.id, **{**dict(strategy="balanced"), **s.st}))
        def room(h, name="En ucuz oda", cat="standard"):
            r = M.RoomType(hotel_id=h.id, raw_name=name, category=cat, mapped_by="rule", confidence=1.0, reviewed=True)
            db.add(r)
            db.flush()
            return r
        rows = []
        today = s.today
        def put(r, key, f):
            rng = random.Random(f"{seed}{key}")
            for k in range(-50 if s.history else 0, 61):
                d = today + timedelta(days=k)
                eps = 1 + rng.gauss(0, s.noise if key != "own" else s.noise / 4)
                for seen in [x for b in (LOOKS if s.history else (0,)) if (x := today - timedelta(days=b)) <= d and (d - x).days <= 60] or [d]:
                    v = f(d, seen)
                    p = round(v * eps, 2) if v else None
                    if own_now is not None and key == "own" and d in own_now and seen == today:
                        p = own_now[d]
                    elif own_now is not None and key == "own" and d in (was or {}).get(seen, {}):
                        p = was[seen][d]
                    rows.append(dict(room_type_id=r.id, stay_date=d, observed_at=datetime.combine(seen, time(6), tzinfo=timezone.utc),
                                     price_original=p, currency="EUR", price_eur=p, available_rooms=None, source="t"))
        rts = {"": room(own)}
        put(rts[""], "own", s.own or (lambda d, seen: s.base * we(d)))
        for name, f in s.rooms.items():
            rts[name] = room(own, name, "deluxe")
            if callable(f):
                put(rts[name], name, f)
            else:
                db.add(M.AppSetting(key=f"offer:{own.id}", value={"at": today.isoformat(), "rooms": [["En ucuz oda", 2, 1.0], [name, 2, f]]}))
        for j, lv in enumerate(s.levels):
            c = hotel(j + 1)
            db.add(M.CompetitorSet(hotel_id=own.id, competitor_hotel_id=c.id, rank=j + 1, similarity_score=0.8, distance_km=0.1, is_manual=False))
            put(room(c), f"r{j}", lambda d, seen, j=j, lv=lv: (m := s.rival(j, d, seen) if s.rival else 1.0) and lv * s.base / 100 * we(d) * m)
        db.execute(M.RateSnapshot.__table__.insert(), rows)
        for name, price in s.normal.items():
            db.add(M.RoomNormal(room_type_id=rts[name].id, price_eur=price))
        memory = {N(s.night): s.last} if s.last else notes or {}
        for d, note in memory.items():
            db.add(M.PriceSuggestion(room_type_id=rts[""].id, stay_date=d, suggested_price=1, rationale={"normal": note}, model_version="t",
                                     created_at=datetime.combine(today - timedelta(days=1), time(7), tzinfo=timezone.utc)))
        for d, (score, hol, ev) in s.demand.items():
            db.add(M.DemandSignal(province="İzmir", date=d, demand_score=score, holiday_score=hol, event_score=ev, source="t"))
        db.flush()
        real = ical.own_occupancy
        ical.own_occupancy = lambda db_, h, a, b: {a + timedelta(days=i): s.occ(a + timedelta(days=i)) for i in range((b - a).days + 1)} if s.occ else {}
        try:
            out = pricing.generate_for_hotel(db, own, today, today + timedelta(days=days or 60), as_of=today, persist=False, coefs=[1.0] * 12)
        finally:
            ical.own_occupancy = real
        want = rts[s.room].id
        return {x.stay_date: x for x in out if x.room_type_id == want}
    finally:
        db.rollback()
        db.close()


def judge(s: S, x) -> tuple[str, float | None, float | None, str]:
    """(iyi / zayıf / KÖTÜ / yok, öneri, otelin fiyatı, fiil)."""
    if x is None:
        return "yok", None, None, "-"
    r, p = x.rationale, float(x.suggested_price)
    own = r["own_price"]
    act = r["action"]
    if s.right is None:
        return ("iyi" if act in s.acts else "KÖTÜ"), p, own, act
    off = abs(p / s.right - 1)
    wrong = own and (p / own - 1) * (s.right / own - 1) < 0 and abs(p / own - 1) >= 0.03 and abs(s.right / own - 1) >= 0.03
    small = own and off <= 0.05 and abs(p / own - 1) <= 0.05
    v = "KÖTÜ" if wrong or off > s.tol[1] or act not in s.acts and not small else "iyi" if off <= s.tol[0] else "zayıf"
    return v, p, own, act


# --- senaryolar
LIST: list[S] = []
n = N(13)
H, U, D = ("hold",), ("raise",), ("lower",)


def add(*a, **k) -> None:
    LIST.append(S(*a, **k))


def one(m: float, night: date = n) -> Callable:
    """Bütün rakipler o gece m katı."""
    return lambda j, d, s: m if d == night else 1.0


def some(which: set, m: float, night: date = n) -> Callable:
    """Yalnız bu rakipler o gece m katı."""
    return lambda j, d, s: m if d == night and j in which else 1.0


def gone(which: set, m: float = 1.0, night: date = n) -> Callable:
    """Bu rakipler o gece satışta değil, kalanlar m katı."""
    return lambda j, d, s: None if d == night and j in which else m if d == night else 1.0


def since(m: float, day: date = T) -> Callable:
    """Rakipler o günden sonra bütün gecelerin fiyatını m katına çıkardı."""
    return lambda j, d, s: m if s >= day and d >= day else 1.0


def ramp(j: int, d: date, s: date) -> float:
    return 1 + max(0, (d - T).days) * 0.012


def down(j: int, d: date, s: date) -> float:
    return 1 - max(0, (d - T).days) * 0.008


def o1(price: float, night: date = n) -> Callable:
    """Otelin yalnız o geceki fiyatı farklı."""
    return lambda d, s: price if d == night else 100 * we(d)


g = "A Piyasa oynaması"
add("Hiçbir şey değişmedi", g, 100, H)
add("Hiçbir şey değişmedi, cumartesi", g, 110, H, night=10)
for m in (1.1, 1.2, 1.5, 2.0, 3.0):
    add(f"Bütün rakipler o gece x{m}", g, 100 * (1 + (m - 1) * .85), U if m > 1.2 else ("raise", "hold"), rival=one(m), tol=(.12, .25))
for m in (.9, .8, .6):
    add(f"Bütün rakipler o gece x{m}", g, 100, H, rival=one(m))
add("Yarısı %60 pahalandı, yarısı aynı", g, 118, ("raise", "hold"), rival=some({0, 2, 4, 6}, 1.6), tol=(.15, .3))
add("8 rakipten 3'ü %60 pahalandı", g, 105, ("raise", "hold"), rival=some({1, 3, 5}, 1.6), tol=(.12, .25))
add("Yarısı pahalandı, yarısı ucuzladı", g, 100, ("raise", "hold", "lower"), rival=lambda j, d, s: (1.4 if j % 2 else .75) if d == n else 1, tol=(.12, .25))
add("Tek rakip x5 (yanlış fiyat)", g, 100, H, rival=some({3}, 5))
add("Tek rakip x0,2 (yanlış fiyat)", g, 100, H, rival=some({3}, .2))
add("İki rakip x4 (yanlış fiyat)", g, 100, H, rival=some({3, 4}, 4))
add("Üç gecelik festival, hepsi x1,6", g, 150, U, rival=lambda j, d, s: 1.6 if N(12) <= d <= N(14) else 1, tol=(.12, .25))
add("On gecelik bayram, hepsi x1,6", g, 150, U, rival=lambda j, d, s: 1.6 if N(8) <= d <= N(17) else 1, tol=(.12, .25))
add("Üç haftalık fuar dönemi, hepsi x1,5", g, 143, U, rival=lambda j, d, s: 1.5 if N(3) <= d <= N(24) else 1, tol=(.12, .25))
g = "B Pazar bütün gecelerde kaydı"
for m in (1.3, .8):
    add(f"Rakipler bugün bütün gecelerde x{m}, yakın gece", g, 100, H, rival=since(m), night=6)
    add(f"Rakipler bugün bütün gecelerde x{m}, 13. gece", g, 100, H, rival=since(m))
    add(f"Rakipler bugün bütün gecelerde x{m}, 40. gece", g, 100, H, rival=since(m), night=41)
add("Sezon açılıyor: rakipler her gece biraz pahalı, otel sabit (20. gece)", g, 100, H, rival=ramp, night=20)
add("Sezon açılıyor: rakipler her gece biraz pahalı, otel sabit (50. gece)", g, 100, H, rival=ramp, night=48)
add("Sezon kapanıyor: rakipler giderek ucuz, otel sabit (40. gece)", g, 100, H, rival=down, night=41)
add("Sezon açılıyor, otel de aynı artışı yapmış", g, 100 * 1.48, H, rival=ramp, own=lambda d, s: 100 * we(d) * ramp(0, d, s), night=41)
g = "C Dolan rakipler"
add("1 rakip satışta değil, kalanlar aynı", g, 100, H, rival=gone({2}))
add("3 rakip satışta değil, kalanlar aynı", g, 104, ("hold", "raise"), rival=gone({1, 4, 6}), tol=(.10, .2))
add("5 rakip satışta değil, kalanlar aynı", g, 110, ("hold", "raise"), rival=gone({0, 2, 4, 5, 6}), tol=(.12, .25))
add("5 rakip satışta değil, kalanlar x1,6", g, 155, U, rival=gone({0, 2, 4, 5, 6}, 1.6), tol=(.12, .25))
add("7 rakip satışta değil, kalan x1,8", g, 140, U, rival=gone(set(range(7)), 1.8), tol=(.15, .3))
add("7 rakip satışta değil, kalan aynı fiyat", g, 115, ("raise", "hold"), rival=gone(set(range(7))), tol=(.18, .3))
add("Hepsi satışta değil", g, 135, U, rival=gone(set(range(8))), tol=(.12, .25))
add("Hepsi satışta değil, bu gece", g, 135, U, rival=gone(set(range(8)), night=T), night=0, tol=(.12, .25))
add("Yalnız ucuzlar doldu, pahalılar aynı", g, 106, ("raise", "hold"), rival=gone({0, 1, 2, 3}), tol=(.12, .25))
add("Yalnız pahalılar doldu, ucuzlar aynı", g, 104, ("raise", "hold"), rival=gone({4, 5, 6, 7}), tol=(.12, .25))
add("5 rakip kış boyu kapalı", g, 100, H, rival=lambda j, d, s: None if j < 5 and d >= T else 1)
add("Bütün rakipler kış boyu kapalı", g, 100, H, rival=lambda j, d, s: None if d >= T else 1)
add("5 rakip her cumartesi en az iki gece istiyor (tek gece fiyatı yok)", g, 110, ("hold", "raise"), night=10, rival=lambda j, d, s: None if j < 5 and d.weekday() == 5 else 1, tol=(.12, .25))
add("5 rakip 8 gece üst üste dolu, kalanlar x1,3", g, 128, U, rival=lambda j, d, s: (None if j < 5 else 1.3) if N(9) <= d <= N(16) else 1, tol=(.15, .25))
add("Rakipler dolmuş ama kalanlar ucuzlamış", g, 100, H, rival=gone({0, 1, 2, 3}, .8))
add("7 rakip satışta değil, kalan x5 (yanlış)", g, 135, U, rival=gone(set(range(7)), 5), tol=(.2, .35))
add("6 rakip satışta değil, kalan 2 aynı fiyat", g, 115, ("raise", "hold"), rival=gone(set(range(6))), tol=(.12, .3))
add("Gece yaklaşırken 4 rakip dolu, kalan x1,2", g, 122, U, night=2, rival=gone({0, 2, 4, 6}, 1.2, N(2)), tol=(.12, .25))
g = "D Otelin kendi fiyatı"
add("Yanlış girilmiş: 10 € (olağan 100)", g, 100, U, own=o1(10), tol=(.15, .3))
add("Yanlış girilmiş: 1000 € (olağan 100)", g, 100, D, own=o1(1000), tol=(.15, .3))
add("O gece %40 ucuz kalmış, normal fiyat yazılmamış", g, 60, H, own=o1(60))
add("O gece %40 ucuz kalmış, normal fiyat 100", g, 100, U, own=o1(60), normal={"": 100})
add("O gece %40 pahalı kalmış", g, 140, H, own=o1(140))
add("O gece otelin fiyatı yok", g, 100, ("set",), own=lambda d, s: None if d == n else 100 * we(d))
add("Bu gece son dakika indirimi yapmış (60), doluluk bilinmiyor", g, 60, H, night=1, own=o1(60, N(1)))
add("Yoğun gece, otel fiyatı zaten 155 yapmış (rakip x1,6)", g, 155, H, own=o1(155), rival=one(1.6))
add("Yoğun gece, otel 220 yapmış (rakip x1,6)", g, 220, H, own=o1(220), rival=one(1.6))
add("Otel hafta sonu zam yapmıyor, rakipler %10 yapıyor", g, 100, H, own=lambda d, s: 100, night=10)
add("Otel hafta sonu %40 zam yapıyor, rakipler %10", g, 140, H, own=lambda d, s: 100 * (1.4 if d.weekday() in (4, 5) else 1), night=10, tol=(.15, .3))
add("Otel hep aynı fiyat, rakipler hafta sonu x1,5", g, 140, U, own=lambda d, s: 100, rival=lambda j, d, s: 1.5 / 1.1 if d.weekday() in (4, 5) else 1, night=10, tol=(.12, .3))
add("Ucuz oda bitti, Google'da pahalı odası görünüyor (170)", g, 170, ("hold", "raise"), own=o1(170), rooms={"Suit": 1.7}, tol=(.10, .2))
add("Otel yeni bağlandı, geçmiş yok, rakipler x1,5", g, 143, U, history=False, rival=one(1.5), tol=(.12, .25))
add("Otel yalnız bu gece için fiyat açmış", g, None, ("hold", "set"), own=lambda d, s: 100 if d == n else None)
add("Pahalı otel (1.500 €), rakipler x1,3", g, 1500 * 1.25, U, base=1500, rival=one(1.3), tol=(.12, .25))
add("Çok ucuz otel (12 €), değişiklik yok", g, 12, H, base=12)
add("Ucuz oda bitti, pahalı odası görünüyor: suitin önerisi", g, 170, H, own=o1(170), rooms={"Suit": 1.7}, room="Suit", tol=(.10, .2))
g = "E Doluluk ve son günler"
add("Bu gece, otel boş, pazar aynı", g, 100, H, night=0, occ=lambda d: .2)
add("Bu gece, otel boş, rakipler x0,8", g, 100, H, night=0, occ=lambda d: .2, rival=one(.8, T))
add("Bu gece, otel boş, rakipler x1,3", g, 100, H, night=0, occ=lambda d: .2, rival=one(1.3, T))
add("Bu gece, otel boş, rakipler x1,6 (yoğun)", g, 150, U, night=0, occ=lambda d: .3, rival=one(1.6, T), tol=(.15, .3))
add("Otel %95 dolu, rakipler x0,7", g, 100, ("hold", "raise"), occ=lambda d: .95 if d == n else .5, rival=one(.7), tol=(.10, .2))
add("Otel %95 dolu, geceye 30 gün, pazar aynı", g, 110, H, night=30, occ=lambda d: .95 if d == N(30) else .3)
add("Otel boş, komşu geceler dolu, pazar aynı", g, 100, H, night=5, occ=lambda d: .1 if d == N(5) else .8)
add("Uzak gece (55. gün), rakipler x0,7", g, 100, H, night=55, rival=one(.7, N(55)))
add("Uzak gece (55. gün), rakipler x1,6", g, 150, U, night=55, rival=one(1.6, N(55)), tol=(.12, .25))
g = "F Takvim bilgisi"
add("Bayram ama rakipler aynı fiyatta", g, 100, H, demand={n: (90, 90, 0)})
add("Bayram, rakipler x0,8", g, 100, H, demand={n: (90, 90, 0)}, rival=one(.8))
add("Talep skoru 0, rakipler aynı", g, 100, H, demand={n: (0, 0, 0)})
add("Talep skoru 100, rakipler aynı", g, 100, H, demand={n: (100, 0, 0)})
add("Talep skoru 100, rakipler x0,8", g, 100, H, demand={n: (100, 0, 0)}, rival=one(.8))
g = "G Az ya da eksik veri"
for k in (0, 1, 2, 3):
    add(f"{k} rakip, pazar aynı", g, 100, H, levels=LEVELS[2:2 + k])
for k in (1, 2, 3):
    add(f"{k} rakip, o gece x1,5", g, {1: 100, 2: 100, 3: 120}[k], ("raise", "hold"), levels=LEVELS[2:2 + k], rival=one(1.5), tol=(.15, .3))
add("Rakip fiyatlarının yarısı okunamadı", g, 100, H, rival=lambda j, d, s: None if (j * 7 + d.toordinal() * 3) % 5 < 2 else 1)
add("Rakipler çok farklı düzeyde (30-400 €)", g, 100, H, levels=[30, 45, 60, 100, 150, 220, 300, 400])
add("Rakipler çok farklı düzeyde, hepsi x1,5", g, 143, U, levels=[30, 45, 60, 100, 150, 220, 300, 400], rival=one(1.5), tol=(.12, .25))
add("Rakip fiyatları çok oynak (±%15)", g, 100, H, noise=.12, tol=(.12, .2))
add("Bir rakip takipten yeni çıktı, biri yeni girdi", g, 100, H, rival=lambda j, d, s: None if (j == 0 and d >= N(5)) or (j == 1 and d < N(8)) else 1)
g = "H Oda, sınır, strateji"
su = {"Suit": lambda d, s: 180 * we(d)}
add("Suit, pazar aynı", g, 180, H, rooms=su, room="Suit")
add("Suit, rakipler x1,6", g, 270, U, rooms=su, room="Suit", rival=one(1.6), tol=(.12, .25))
add("Suit o gece standartla aynı fiyatta kalmış, normal fiyatı 180", g, 180, U, rooms={"Suit": lambda d, s: 100 if d == n else 180 * we(d)}, room="Suit", normal={"Suit": 180})
add("En çok 120 € sınırı, rakipler x1,6", g, 120, U, st=dict(max_price_eur=120), rival=one(1.6))
add("En az 95 € sınırı, rakipler x0,6", g, 100, H, st=dict(min_price_eur=95), rival=one(.6))
add("En az 130 € sınırı, fiyat 100", g, 130, U, st=dict(min_price_eur=130))
add("Temkinli, rakipler x1,6", g, 135, U, st=dict(strategy="conservative"), rival=one(1.6), tol=(.12, .25))
add("Agresif, rakipler x1,6", g, 158, U, st=dict(strategy="aggressive"), rival=one(1.6), tol=(.12, .25))
add("Temkinli, rakipler x1,2", g, 105, ("raise", "hold"), st=dict(strategy="conservative"), rival=one(1.2))
add("Agresif, rakipler x1,2", g, 112, U, st=dict(strategy="aggressive"), rival=one(1.2), tol=(.08, .2))
g = "I Otelin konumu"
add("Otel rakiplerinin %50 üstünde (bilerek), pazar aynı", g, 150, H, own=lambda d, s: 150 * we(d))
add("Otel rakiplerinin %50 üstünde, rakipler x1,6", g, 195, U, own=lambda d, s: 150 * we(d), rival=one(1.6), tol=(.12, .25))
add("Otel rakiplerinin yarısı fiyatta, rakipler x1,6", g, 75, U, own=lambda d, s: 50 * we(d), rival=one(1.6), tol=(.12, .25))
add("Otel rakiplerinin yarısı fiyatta, rakipler x0,6", g, 50, H, own=lambda d, s: 50 * we(d), rival=one(.6))
add("Otel rakiplerinin %50 üstünde, rakipler kalıcı x1,3", g, 150, H, own=lambda d, s: 150 * we(d), rival=since(1.3))
g = "J Normal fiyat"
raised = {"base": 100, "rise_pct": 40, "typed": None, "raised": False, "full": False, "often": [0, 0], "often_pct": 0}
add("Normal 100, pazar aynı", g, 100, H, normal={"": 100})
add("Normal 120, otel 100'e satıyor", g, 120, U, normal={"": 120})
add("Normal 120, rakipler x0,6", g, 120, U, normal={"": 120}, rival=one(.6))
add("Normal 90, otel 100'e satıyor, pazar aynı", g, 100, H, normal={"": 90})
add("Normal 100, rakipler x1,6", g, 150, U, normal={"": 100}, rival=one(1.6), tol=(.12, .25))
add("Normal 150, en yüksek sınır 120", g, 150, U, normal={"": 150}, st=dict(max_price_eur=120))
add("Zam uygulanmıştı, sıkışma geçti", g, 100, D, own=o1(140), last=raised)
add("Zam uygulanmıştı, sıkışma sürüyor", g, 145, ("hold", "raise"), own=o1(140), last=raised, rival=one(1.6), tol=(.12, .25))
add("Zam uygulanmıştı, sıkışma hafifledi", g, 117, D, own=o1(140), last={**raised, "rise_pct": 45}, rival=one(1.3), tol=(.12, .25))
add("Zam önerilmişti, otelci uygulamadı, sıkışma geçti", g, 100, H, last=raised)
add("Fiyatı hiç görülmeyen otel, normal 100, pazar aynı", g, 100, ("set",), own=lambda d, s: None, normal={"": 100})
add("Fiyatı hiç görülmeyen otel, normal 100, rakipler x1,6", g, 148, ("set",), own=lambda d, s: None, normal={"": 100}, rival=one(1.6), tol=(.12, .25))
add("Fiyatı görülmeyen suit, normal 180, rakipler x1,6", g, 265, ("set",), rooms={"Suit": lambda d, s: None}, room="Suit", normal={"Suit": 180}, rival=one(1.6), tol=(.12, .25))
