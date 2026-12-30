"""Satışı sayılamayan otelin kuralı: normal fiyat, yalnız pazar sıkışınca zam, sıkışma geçince normal fiyata dönüş.

Takvimi olmayan otelin (ya da takvimi ancak oda tipinin hepsi dolunca kapanan otelin) kaç oda sattığı bilinmez. Bilinmeyen
satışla indirim önermek otele zarar ettirebilir; bu yüzden:

1. Otelci her oda tipinin normal fiyatını yazar. Öneri hiçbir koşulda bunun altına inmez. Otelci o gece için kendisi daha
   yüksek bir fiyat koyduysa (sezon, hafta sonu) o fiyat geçerlidir; öneri onun da altına inmez.
2. Zam yalnız o geceye özgü sıkışmada önerilir: rakipler o gece alışılmış fiyatlarının üstüne çıkmış ya da olağandan çok
   rakip dolmuş. Pazarın topluca kayması (sezon, kur) sıkışma değildir; o zaman otelciye normal fiyatını gözden geçirmesi söylenir.
3. Sıkışma geçince önerdiğimiz zam geri alınır: "normal fiyatınıza dönün".

Normal fiyat yazılmadıysa otelin o geceki kendi fiyatı normal sayılır; öneri yine onun altına inmez.
Ölçüm: docs/YAPILANLAR.md §36.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import PriceSuggestion, RoomNormal, utcnow
from app.services.market_level import SOLD_OUT

KEEP = 1.03        # fiyat, zamsız fiyatın bu kadar üstündeyse yükseltilmiş sayılır
MOVED = 1.10       # komşu gecelerin düzeyi zamsız fiyatı bu kadar geçtiyse otelci o dönemi pahalandırmıştır: dönülecek fiyat odur
QUIET = 0.12       # pazarın o geceki hareketinin bu kadarı olağan oynamadır
SHARE = 1.5        # fazlasının ne kadarı önerilir; öneri pazarın kendi hareketini hiçbir zaman aşmaz
MOST = 1.5         # en büyük zam
EVIDENCE = 3       # bundan az rakibin durumu biliniyorsa sıkışma denmez
SHIFTED = 0.08     # pazar topluca bu kadar pahalandıysa normal fiyatın gözden geçirilmesi istenir
ABOVE, BELOW = 1.15, 0.80  # tek gecenin fiyatı alışılmışın bu kadar üstünde ya da altında kalmışsa otelciye hatırlatılır
WRONG_LOW, WRONG_HIGH = 2.0, 3.0  # fiyat olması gerekenin yarısı ya da üç katıysa yanlış girilmiş sayılır
START_DAYS = 60    # başlangıç değeri önümüzdeki bu kadar gecenin en düşük fiyatıdır
FILL_DAYS = 35     # oda tipinin ne sıklıkta dolduğu son bu kadar geceden okunur
FILL_PRIOR = 5     # az gecede oran olağana çekilir
FILL_USUAL = 0.35  # benzer gecelerinin bu kadarı dolan tipin fiyatı yerindedir
FILL_SHARE, FILL_MOST = 0.40, 0.15  # fazlasının zamma çevrilen payı ve en büyük zam


@dataclass
class Rule:
    """Bir odanın bir gecesi için kuralın bildikleri."""
    typed: float | None = None       # otelcinin yazdığı normal fiyat
    last: dict | None = None         # gecenin son önerisinde saklanan Night.note()
    full: bool = False               # oda tipi takvimde bu gece kapalı
    often: tuple[int, int] = (0, 0)  # oda tipi takviminde benzer gecelerin (dolan, bilinen) sayısı


@dataclass
class Night:
    """Bir odanın bir gecesi: sıkışma olmasa geçerli fiyat ve bu geceye özgü zam."""
    base: float                  # öneri bunun altına inmez
    rise: float = 0.0            # 0,2 = %20 zam
    typed: float | None = None   # otelcinin yazdığı normal fiyat
    raised: bool = False         # otelin şu anki fiyatı önerdiğimiz bir zamdan kalma
    wrong: bool = False          # şu anki fiyat yanlış girilmiş görünüyor
    full: bool = False           # oda tipi takvimde bu gece kapalı
    often: tuple[int, int] = (0, 0)  # oda tipi takviminde benzer gecelerin (dolan, bilinen) sayısı

    def note(self) -> dict:
        """Öneriyle saklanır; ertesi gün otelin zamsız fiyatı buradan bilinir."""
        return {"base": round(self.base, 2), "rise_pct": round(self.rise * 100, 1), "typed": self.typed, "raised": self.raised, "full": self.full, "often": list(self.often),
                "often_pct": round(fills(*self.often) * 100, 1)}


@dataclass
class Market:
    """O gecenin pazarı."""
    move: float = 0.0    # rakipler o geceye özgü olarak alışılmışın ne kadar üstünde (dolanlar dahil)
    extra: int = 0       # olağandan fazla dolan rakip
    gone: int = 0        # satışta görünmeyen rakip
    known: int = 0       # durumu bilinen rakip
    shift: float = 1.0   # pazarın topluca kayması


def unraised(own: float | None, last: dict | None) -> tuple[float | None, bool]:
    """(otelin o gece için zamsız fiyatı, şu anki fiyat önerdiğimiz bir zamdan mı kalma). last: gecenin son önerisinin note() kaydı."""
    if not last or own is not None and (own <= last["base"] * KEEP or not (last["raised"] or last["rise_pct"] > 0)):
        return own, False
    return last["base"], own is not None


def squeeze(m: Market, bold: float = 1.0) -> float:
    """Pazarın o geceye özgü hareketinden zam payı. bold: otelcinin seçtiği strateji (temkinli < 1 < cesur)."""
    if m.known < EVIDENCE:
        return 0.0
    share = SHARE * (m.move - QUIET)
    if m.extra >= SOLD_OUT:
        share = max(share, m.move)
    return max(0.0, min(MOST, m.move, bold * share))


def fills(full: int, nights: int) -> float:
    """Oda tipi benzer gecelerde sık sık doluyorsa zam payı. Kapalı gece satış sayısı değildir; yalnız "hep doluyor" der."""
    share = (full + FILL_USUAL * FILL_PRIOR) / (nights + FILL_PRIOR)
    return max(0.0, min(FILL_MOST, FILL_SHARE * (share - FILL_USUAL)))


def night(own: float | None, rule: Rule, level: float | None, rise: float) -> Night | None:
    """own: şu an görülen fiyat; level: otelin bu dönemdeki alışılmış fiyatı (zamlar çıkarılmış). Hiçbiri bilinmiyorsa None.

    Zam alışılmış fiyata eklenir: otelci yoğun geceyi kendisi pahalandırdıysa aynı yoğunluk ikinci kez eklenmez."""
    typed = rule.typed
    base, raised = unraised(own, rule.last)
    usual = max(level or 0.0, typed or 0.0)
    rise = (1 + rise) * (1 + fills(*rule.often)) - 1
    if raised and level and level > base * MOVED:
        base = level
    wrong = bool(own and usual and (own * WRONG_LOW <= usual or own >= WRONG_HIGH * usual * (1 + rise)))
    base = usual if wrong else max(base or level or 0.0, typed or 0.0)
    if not base:
        return None
    return Night(base, max(0.0, min(base, usual or base) * (1 + rise) / base - 1), typed, raised, wrong, rule.full, rule.often)


def reason(n: Night, m: Market, action: str, own: float | None, level: float | None, compared: bool, weekend: bool) -> tuple[str, str]:
    """(senaryo kodu, otelcinin okuyacağı başlık). compared: kıyas için yeterli rakip var."""
    normal = "normal fiyatınız" if n.typed and n.base <= n.typed * KEEP else "fiyatınız"
    if n.wrong:
        return "wrong_price", f"Bu gecenin fiyatını kontrol edin: €{own:.0f}, {'normal' if n.typed == n.base else 'alışılmış'} fiyatınız €{n.base:.0f}"
    if n.full and action != "raise":
        return "type_full", "Bu oda tipi bu gece dolu ya da satışa kapalı: fiyatınıza dokunmayın"
    squeezed = squeeze(m)
    why = []
    if m.gone >= SOLD_OUT and squeezed:
        why.append(f"{m.known} rakibin {m.gone} tanesi satışta görünmüyor")
    if m.move >= 0.03 and squeezed:
        why.append(f"rakipler alışılmış fiyatlarının %{m.move * 100:.0f} üzerinde")
    if why and action != "raise" or why and n.rise > 0:
        text = ", ".join(why)
        if action == "lower":
            return "easing", f"Sıkışma hafifledi: {text}"
        return "squeeze", f"{'Fiyatınız bu gecenin yoğunluğuna uygun' if action == 'hold' else 'Pazar bu gece sıkışık'}: {text}"
    if fills(*n.often) and action in ("raise", "set"):
        return "often_full", f"Bu oda tipi son {n.often[1]} {'hafta sonu' if weekend else 'hafta içi'} gecesinin {n.often[0]} tanesinde doldu"
    if action == "lower":
        return "back_to_normal", f"Pazardaki sıkışma geçti: {'normal fiyatınıza' if normal.startswith('normal') else 'önceki fiyatınıza'} dönün"
    if action == "raise":
        return "below_normal", "Normal fiyatınızın altındasınız. Bilerek indirdiyseniz Ayarlar'dan normal fiyatınızı güncelleyin"
    if not compared:
        return "no_comp", f"Kıyas için yeterli rakip fiyatı yok: {normal} geçerli"
    if m.shift >= 1 + SHIFTED:
        return "market_shift", f"Rakipler bu dönemde topluca %{(m.shift - 1) * 100:.0f} pahalandı: normal fiyatınızı gözden geçirin"
    if own and level and not n.typed and own <= BELOW * level:
        return "below_usual", f"Bu gece alışılmış fiyatınızın %{(1 - own / level) * 100:.0f} altındasınız; bilerek indirmediyseniz düzeltin"
    if own and level and own >= ABOVE * max(level, n.typed or 0):
        return "above_usual", f"Pazarda sıkışma yok ve bu gece alışılmış fiyatınızın %{(own / max(level, n.typed or 0) - 1) * 100:.0f} üstündesiniz; bilerek yükselttiyseniz değiştirmeyin"
    return "at_normal", f"Pazarda sıkışma yok: {normal} geçerli" if action == "set" else f"Pazarda sıkışma yok: {normal}ı koruyun"


# ------------------------------------------------------------------------------------------------ saklama
def typed_prices(db: Session, room_ids: list[int]) -> dict[int, float]:
    """Oda → otelcinin yazdığı normal fiyat."""
    q = select(RoomNormal.room_type_id, RoomNormal.price_eur).where(RoomNormal.room_type_id.in_(room_ids or [0]))
    return {r: float(p) for r, p in db.execute(q)}


def save(db: Session, room_id: int, price: float | None) -> None:
    row = db.get(RoomNormal, room_id)
    if price is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(RoomNormal(room_type_id=room_id, price_eur=price))
    else:
        row.price_eur, row.updated_at = price, utcnow()
    db.flush()


def last_notes(db: Session, room_ids: list[int], start: date, end: date, as_of: date) -> dict[tuple[int, date], dict]:
    """(oda, gece) → o gecenin as_of gününe kadarki son önerisinde saklanan not. Bu kurala göre verilmemiş önerinin notu yoktur."""
    newest = (select(PriceSuggestion.room_type_id, PriceSuggestion.stay_date, func.max(PriceSuggestion.id).label("id"))
              .where(PriceSuggestion.room_type_id.in_(room_ids or [0]), PriceSuggestion.stay_date.between(start, end),
                     PriceSuggestion.created_at < datetime.combine(as_of + timedelta(days=1), time(), tzinfo=timezone.utc))
              .group_by(PriceSuggestion.room_type_id, PriceSuggestion.stay_date).subquery())
    rows = db.execute(select(PriceSuggestion.room_type_id, PriceSuggestion.stay_date, PriceSuggestion.rationale).join(newest, newest.c.id == PriceSuggestion.id))
    return {(r, d): n for r, d, why in rows if (n := (why or {}).get("normal"))}


def starting_price(seen: list[float]) -> float | None:
    """Otelci henüz yazmadıysa önerilen başlangıç değeri: görülen kendi fiyatlarının en düşüğü (yanlış girilmiş gibi duranlar hariç).
    Ortancası alınırsa sakin gecelerin fiyatı da yükselir ve oteller zarar eder (docs/YAPILANLAR.md)."""
    return round(min(p for p in seen if p * WRONG_LOW > statistics.median(seen))) if seen else None
