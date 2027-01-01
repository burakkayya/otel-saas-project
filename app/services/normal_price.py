"""iCal paylaşmayan otelin kuralı: normal fiyat, yalnız pazar sıkışınca zam, sıkışma geçince normal fiyata dönüş.

Takvimi görülmeyen otelin dolup dolmadığı bilinmez. Bilinmeyen satışla indirim önermek otele zarar ettirebilir. (Takvimini
paylaşan otelde bu taban yoktur: orada kararı takvimin gösterdiği verir; demand_model ve calendar_price.) Bu yüzden:

1. Otelci her oda tipinin normal fiyatını yazar. Öneri hiçbir koşulda bunun altına inmez. Otelci o gece için kendisi daha
   yüksek bir fiyat koyduysa (sezon, hafta sonu) o fiyat geçerlidir; öneri onun da altına inmez.
2. Zam yalnız o geceye özgü sıkışmada önerilir: rakipler o gece alışılmış fiyatlarının üstüne çıkmış ya da olağandan çok
   rakip dolmuş. Pazarın topluca kayması (sezon, kur) sıkışma değildir; o zaman otelciye normal fiyatını gözden geçirmesi söylenir.
3. Sıkışma geçince önerdiğimiz zam geri alınır: "normal fiyatınıza dönün".
4. Otelci odalarının ortalama yarısından azının dolu olduğunu yazdıysa zam istenmez: pazar sıkışıkken önce boş odası dolar.
   (384 denemede zarar eden otel 5'ten 0'a indi; cevap 10 puan yanlış olsa da.)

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
HALF_EMPTY = 0.50  # otelcinin yazdığı ortalama doluluk bunun altındaysa zam istenmez
SHIFTED = 0.08     # pazar topluca bu kadar pahalandıysa normal fiyatın gözden geçirilmesi istenir
ABOVE, BELOW = 1.15, 0.80  # tek gecenin fiyatı alışılmışın bu kadar üstünde ya da altında kalmışsa otelciye hatırlatılır
WRONG_LOW, WRONG_HIGH = 2.0, 3.0  # fiyat olması gerekenin yarısı ya da üç katıysa yanlış girilmiş sayılır
ASK_DAYS = 30      # yazılan normal fiyat bu kadar gün sonra yeniden sorulur: sezon değişince eskisi zarar ettirir
START_DAYS = 60    # başlangıç değeri önümüzdeki bu kadar gecenin en düşük fiyatıdır


@dataclass
class Rule:
    """Bir odanın bir gecesi için kuralın bildikleri."""
    typed: float | None = None       # otelcinin yazdığı normal fiyat
    last: dict | None = None         # gecenin son önerisinde saklanan Night.note()
    average: float | None = None     # otelcinin yazdığı ortalama doluluk (0–1); bilinmiyorsa None


@dataclass
class Night:
    """Bir odanın bir gecesi: sıkışma olmasa geçerli fiyat ve bu geceye özgü zam."""
    base: float                  # öneri bunun altına inmez
    rise: float = 0.0            # 0,2 = %20 zam
    typed: float | None = None   # otelcinin yazdığı normal fiyat
    raised: bool = False         # otelin şu anki fiyatı önerdiğimiz bir zamdan kalma
    wrong: bool = False          # şu anki fiyat yanlış girilmiş görünüyor
    average: float | None = None  # otelin yarısı boş diye zam istenmedi: yazılan ortalama doluluk
    was: float | None = None     # otelin normal fiyatın altındaki kendi fiyatı; yükseltme önerisine uyulduysa buradan bilinir

    def note(self) -> dict:
        """Öneriyle saklanır; ertesi gün otelin zamsız fiyatı buradan bilinir."""
        note = {"base": round(self.base, 2), "rise_pct": round(self.rise * 100, 1), "typed": self.typed, "raised": self.raised}
        return {**note, "was": round(self.was, 2)} if self.was else note


@dataclass
class Market:
    """O gecenin pazarı."""
    move: float = 0.0    # rakipler o geceye özgü olarak alışılmışın ne kadar üstünde (dolanlar dahil)
    extra: int = 0       # olağandan fazla dolan rakip
    gone: int = 0        # satışta görünmeyen rakip
    known: int = 0       # durumu bilinen rakip
    shift: float = 1.0   # pazarın topluca kayması


def unraised(own: float | None, last: dict | None) -> tuple[float | None, bool]:
    """(otelin o gece için zamsız fiyatı, şu anki fiyat önerdiğimiz bir zamdan mı kalma). last: gecenin son önerisinin note() kaydı.

    Normal fiyata yükseltme önerisine uyulduysa otelin eski fiyatı döner: otelci normal fiyatını sonradan indirirse o gece de iner."""
    was = last.get("was") if last else None
    if was and own is not None and own > was * KEEP and last["base"] / KEEP <= own <= last["base"] * KEEP:
        return was, False
    if not last or own is not None and (own <= last["base"] * KEEP or not (last["raised"] or last["rise_pct"] > 0)):
        return own, False
    return was or last["base"], own is not None


def squeeze(m: Market, bold: float = 1.0) -> float:
    """Pazarın o geceye özgü hareketinden zam payı. bold: otelcinin seçtiği strateji (temkinli < 1 < cesur)."""
    if m.known < EVIDENCE:
        return 0.0
    share = SHARE * (m.move - QUIET)
    if m.extra >= SOLD_OUT:
        share = max(share, m.move)
    return max(0.0, min(MOST, m.move, bold * share))


def night(own: float | None, rule: Rule, level: float | None, rise: float) -> Night | None:
    """own: şu an görülen fiyat; level: otelin bu dönemdeki alışılmış fiyatı (zamlar çıkarılmış). Hiçbiri bilinmiyorsa None.

    Zam alışılmış fiyata eklenir: otelci yoğun geceyi kendisi pahalandırdıysa aynı yoğunluk ikinci kez eklenmez."""
    typed, empty = rule.typed, rule.average is not None and rule.average < HALF_EMPTY
    rise = 0.0 if empty else rise
    base, raised = unraised(own, rule.last)
    usual, chosen = max(level or 0.0, typed or 0.0), base
    if raised and level and level > base * MOVED:
        base = level
    wrong = bool(own and usual and (own * WRONG_LOW <= usual or own >= WRONG_HIGH * usual * (1 + rise)))
    base = usual if wrong else max(base or level or 0.0, typed or 0.0)
    if not base:
        return None
    return Night(base, max(0.0, min(base, usual or base) * (1 + rise) / base - 1), typed, raised, wrong, rule.average if empty else None,
                 chosen if chosen and not wrong and chosen * KEEP < base else None)


def reason(n: Night, m: Market, action: str, own: float | None, level: float | None, compared: bool) -> tuple[str, str]:
    """(senaryo kodu, otelcinin okuyacağı başlık). compared: kıyas için yeterli rakip var."""
    normal = "normal fiyatınız" if n.typed and n.base <= n.typed * KEEP else "fiyatınız"
    if n.wrong:
        return "wrong_price", f"Bu gecenin fiyatını kontrol edin: €{own:.0f}, {'normal' if n.typed == n.base else 'alışılmış'} fiyatınız €{n.base:.0f}"
    squeezed = squeeze(m)
    why = []
    if m.gone >= SOLD_OUT and squeezed:
        why.append(f"{m.known} rakibin {m.gone} tanesi satışta görünmüyor")
    if m.move >= 0.03 and squeezed:
        why.append(f"rakipler alışılmış fiyatlarının %{m.move * 100:.0f} üzerinde")
    if why and n.average is not None and action != "raise":
        return "half_empty", f"Pazar bu gece sıkışık ama odalarınızın ortalama %{n.average * 100:.0f}'i dolu: önce odalarınız dolsun, {normal}{'a dönün' if action == 'lower' else 'ı koruyun'}"
    if why and action != "raise" or why and n.rise > 0:
        text = ", ".join(why)
        if action == "lower":
            return "easing", f"Sıkışma hafifledi: {text}"
        return "squeeze", f"{'Fiyatınız bu gecenin yoğunluğuna uygun' if action == 'hold' else 'Pazar bu gece sıkışık'}: {text}"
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


def old(db: Session, room_ids: list[int]) -> set[int]:
    """Normal fiyatı ASK_DAYS gündür onaylanmamış odalar: sezon değişmiş olabilir."""
    q = select(RoomNormal.room_type_id).where(RoomNormal.room_type_id.in_(room_ids or [0]), RoomNormal.updated_at < utcnow() - timedelta(days=ASK_DAYS))
    return set(db.execute(q).scalars())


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


def last_notes(db: Session, room_ids: list[int], start: date, end: date, as_of: date, rule: str = "normal") -> dict[tuple[int, date], dict]:
    """(oda, gece) → o gecenin as_of gününe kadarki son önerisinde saklanan not. rule: "normal" ya da "calendar" (calendar_price); otel
    takvimini yeni bağladıysa normal fiyat kuralının notu da okunur, yoksa önerdiğimiz zam otelin kendi fiyatı sanılır."""
    newest = (select(PriceSuggestion.room_type_id, PriceSuggestion.stay_date, func.max(PriceSuggestion.id).label("id"))
              .where(PriceSuggestion.room_type_id.in_(room_ids or [0]), PriceSuggestion.stay_date.between(start, end),
                     PriceSuggestion.created_at < datetime.combine(as_of + timedelta(days=1), time(), tzinfo=timezone.utc))
              .group_by(PriceSuggestion.room_type_id, PriceSuggestion.stay_date).subquery())
    rows = db.execute(select(PriceSuggestion.room_type_id, PriceSuggestion.stay_date, PriceSuggestion.rationale).join(newest, newest.c.id == PriceSuggestion.id))
    return {(r, d): n for r, d, why in rows if (n := (why or {}).get(rule) or (why or {}).get("normal"))}


def starting_price(seen: list[float]) -> float | None:
    """Otelci henüz yazmadıysa önerilen başlangıç değeri: görülen kendi fiyatlarının en düşüğü (yanlış girilmiş gibi duranlar hariç).
    Ortancası alınırsa sakin gecelerin fiyatı da yükselir ve oteller zarar eder (docs/YAPILANLAR.md)."""
    return round(min(p for p in seen if p * WRONG_LOW > statistics.median(seen))) if seen else None
