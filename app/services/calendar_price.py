"""Satışı sayılamayan otelin kuralı: fiyat, eldeki kanıta göre iner ya da çıkar.

iCal paylaşmayan otel: otelci ayda bir son 30 gecede ortalama kaç odasının dolu olduğunu söyler; bu, gecelerin ne sıklıkla
dolduğunun yerine geçer (from_average). iCal paylaşan ama satışı sayılamayan otel (oda tipinin tek bağlantısı ya da henüz
öğrenilmemiş takvim): takvim yalnız "bu tip bu gece doldu ya da kapalı" der. İkisinde de düzey sınanabilir: dolmayan otelde
indirim yer açar, dolan otelde para bırakır. Oda oda bağlı otel de satışından öğrenmeye yetecek gece birikene dek bu kuralla fiyatlanır.

Çıkış noktası otelcinin o gece için kendi koyduğu fiyattır (önerilerimiz çıkarılmış). Her indirim iki ayrı kanıt ister:
benzer geceler dolmuyor VE pazar ya da benzer oteller o yönü gösteriyor. Kanıt yoksa fiyat korunur.

- Rakipler bu gece alışılmışın altında ve otel pek dolmuyor: fark kadar indirim.
- Rakipler son haftalarda aynı geceleri topluca ucuzlattı ve otel pek dolmuyor: indirim; puanı kendisine benzeyen otellerin
  fiyatının altına inilmez.
- Otel dolmuyor ve puanı benzeyen otellerden belirgin pahalı: düzey indirimi.
- Pazar o gece sıkışmış: zam (squeeze); hiç dolmayan otelde küçük, arada bir dolan otelde tam.
- Otel sık doluyor: düzey zammı; rakipler topluca pahalandıysa onun yarısı da eklenir.

Ölçüm: docs/YAPILANLAR.md §38.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import PriceSuggestion
from app.services.market_level import SOLD_OUT

QUIET = 0.12           # pazarın o geceki hareketinin bu kadarı olağan oynamadır
SHARE = 1.5            # fazlasının ne kadarı önerilir; öneri pazarın kendi hareketini hiçbir zaman aşmaz
MOST = 1.5             # en büyük zam
EVIDENCE = 3           # bundan az rakibin durumu biliniyorsa sıkışma denmez
WRONG_LOW, WRONG_HIGH = 2.0, 3.0  # fiyat olması gerekenin yarısı ya da üç katıysa yanlış girilmiş sayılır
AVERAGE_FROM, AVERAGE_SHARE, AVERAGE_MOST = 0.5, 0.9, 0.6  # ortalama doluluk → dolu geçen gecelerin payı
SAME = 1.03            # fiyat, önerdiğimiz aralığın bu kadar yakınındaysa önerimizden kalmadır
WINDOW = 35            # son bu kadar gecenin takvimine bakılır
ENOUGH = 21            # bundan az gece izlenmişse indirim önerilmez
USUAL_FULL = 0.20      # benzer gecelerinin bu kadarı dolan otelin düzeyi doğru sayılır
PRIOR = 5              # az gecede oran olağana çekilir
RISE, RISE_MOST = 0.40, 0.15       # sık dolan otelde fazlanın zamma çevrilen payı ve en büyük zam
NEVER, FULL_FROM = 0.04, 0.12      # gecelerinin bu payından azı dolan otel "hiç dolmuyor"; ikincisinden sonra sıkışma zammı tam istenir
QUIET_SHARE = 0.25     # hiç dolmayan otelde sıkışma zammının istenen payı
CUT_MOST = 0.25        # en büyük indirim
DIP, DIP_FULL = 0.05, 0.10         # pazarın o geceki düşüşünün bu kadarı olağandır; benzer gecelerin bundan azı doluyorsa kalanı izlenir
MOVED, MOVED_FULL = 0.04, 0.15     # rakiplerin topluca kayması (log); benzer gecelerin bundan azı doluyorsa düşüş izlenir
SLACK = 0.10           # düşüş izlenirken benzer puanlı otellerin en çok bu kadar altına inilir
UP_FULL, UP_SHARE, UP_GAP = 0.30, 0.50, 0.20  # topluca pahalanma: benzer gecelerin bu kadarı doluyor ve otel zaten pahalı değilse yarısı izlenir
DEAR = 0.30            # hiç dolmayan otel benzer puanlılardan bu kadar pahalıysa (log) fazlası indirilir
EARLY, LATEST, WAIT = 21, 60, 0.5  # gün: uzak gecede indirim yarıya kadar bekletilir


@dataclass
class Evidence:
    """Bir odanın bir gecesi için takvimin ve benzer otellerin gösterdiği."""
    full: bool = False                # takvim bu gece kapalı
    alike: tuple[int, int] = (0, 0)   # benzer gecelerin (dolan, izlenen) sayısı: hafta içi ya da hafta sonu
    all: tuple[int, int] = (0, 0)     # son haftaların bütün geceleri
    gap: float | None = None          # puanı benzeyen otellere göre fiyat farkı (0,3 = %30 pahalı); bilinmiyorsa None
    moved: float = 0.0                # rakiplerin aynı geceler için son haftalardaki toplu fiyat değişikliği, otelinki düşülmüş (log)
    by_type: bool = True              # oda tipinin kendi takvimi; False: bağlı bütün takvimler birlikte
    partial: bool = False             # bağlı takvimler odaların yarısından azını gösteriyor: otelin dolup dolmadığı bilinmez
    last: dict | None = None          # gecenin son önerisinde saklanan Plan.note()
    calendar: bool = True             # False: takvim yok, gece payları otelcinin söylediği ortalamadan
    average: float | None = None      # takvim yokken otelcinin söylediği ortalama doluluk (0–1)

    def note(self) -> dict:
        """Ekranda gösterilen kanıt; öneriyle saklanır."""
        return {"alike": list(self.alike), "all": list(self.all), "gap_pct": None if self.gap is None else round(self.gap * 100), "moved_pct": round(math.expm1(self.moved) * 100),
                "by_type": self.by_type, "full": self.full,
                "calendar": self.calendar, "average": None if self.average is None else round(self.average * 100)}


@dataclass
class Plan:
    base: float                       # otelcinin kendi koyduğu fiyat
    parts: list[tuple[str, float]] = field(default_factory=list)  # (neden, pay); çarpılarak uygulanır
    ours: bool = False                # şu anki fiyat önerimizden kalma
    wrong: bool = False
    full: bool = False
    low: float = 0.0                  # bu gece için şimdiye dek önerilen fiyatların aralığı
    high: float = 0.0

    @property
    def rise(self) -> float:
        return math.prod(1 + x for _, x in self.parts) - 1

    def note(self) -> dict:
        price = self.base * (1 + self.rise)
        return {"base": round(self.base, 2), "low": round(min(self.low or price, self.base, price), 2), "high": round(max(self.high, self.base, price), 2),
                "parts": [[k, round(x * 100, 1)] for k, x in self.parts]}


@dataclass
class Market:
    """O gecenin pazarı."""
    move: float = 0.0    # rakipler o geceye özgü olarak alışılmışın ne kadar üstünde (dolanlar dahil)
    extra: int = 0       # olağandan fazla dolan rakip
    gone: int = 0        # satışta görünmeyen rakip
    known: int = 0       # durumu bilinen rakip
    shift: float = 1.0   # pazarın topluca kayması


def from_average(average: float | None) -> tuple[int, int]:
    """Takvimi olmayan otel için (dolan, izlenen) gece sayısı. Cevap yoksa olağan sayılır: ne düzey zammı ne indirim."""
    share = USUAL_FULL if average is None else max(0.0, min(AVERAGE_MOST, (average - AVERAGE_FROM) * AVERAGE_SHARE))
    return round(share * WINDOW), WINDOW


def squeeze(m: Market, bold: float = 1.0) -> float:
    """Pazarın o geceye özgü hareketinden zam payı. bold: otelcinin seçtiği strateji (temkinli < 1 < cesur)."""
    if m.known < EVIDENCE:
        return 0.0
    share = SHARE * (m.move - QUIET)
    if m.extra >= SOLD_OUT:
        share = max(share, m.move)
    return max(0.0, min(MOST, m.move, bold * share))


def own_choice(own: float | None, last: dict | None) -> tuple[float | None, bool]:
    """(otelcinin o gece için kendi koyduğu fiyat, şu anki fiyat önerimizden mi kalma). Önerdiğimiz aralıktaki fiyat önerimizdir:
    onun üstüne yeniden indirim eklenirse fiyat her gün biraz daha düşer."""
    if not last:
        return own, False
    low, high = last.get("low", last["base"]), last.get("high", last["base"] * (1 + last.get("rise_pct", 0) / 100))
    if own is None or low / SAME <= own <= high * SAME:
        return last["base"], own is not None and abs(own / last["base"] - 1) >= SAME - 1
    return own, False


def night(own: float | None, e: Evidence, m: Market, price: float | None, level: float | None, *, special: bool = False, lead: int = 0,
          bold: float = 1.0, idle: bool = False) -> Plan | None:
    """price: pazarın bu gece otele söylediği fiyat; level: otelin bu dönemdeki alışılmış fiyatı. bold: otelcinin seçtiği strateji.
    idle: gece yakın ve otel boş; zam istenmez."""
    base, ours = own_choice(own, e.last)
    if base is None and not level:
        return None
    up = 0.0 if idle else squeeze(m, bold)
    wrong = bool(own and level and not ours and (own * WRONG_LOW <= level or own >= WRONG_HIGH * level * (1 + up)))
    if wrong or base is None:
        base = level
    same = bool(e.last and "low" in e.last and e.last["base"] == round(base, 2))
    out = Plan(base, [], ours, wrong, e.full, e.last["low"] if same else 0.0, e.last["high"] if same else 0.0)
    (full, seen), (every, nights) = e.alike, e.all
    known, share, often = nights >= ENOUGH, full / seen if seen else 0.0, (full + USUAL_FULL * PRIOR) / (seen + PRIOR)
    if known:
        up *= QUIET_SHARE + (1 - QUIET_SHARE) * min(1.0, every / nights / FULL_FROM)
    squeezed = max(0.0, min(base, level or base) * (1 + up) / base - 1)  # otelci geceyi kendisi pahalandırdıysa aynı yoğunluk ikinci kez eklenmez
    softer = min(1.0, bold)
    if squeezed:
        out.parts.append(("squeeze", squeezed))
    if not idle and often > USUAL_FULL and e.moved > -MOVED:
        out.parts.append(("often", softer * min(RISE_MOST, RISE * (often - USUAL_FULL))))
    if not idle and known and e.moved > MOVED and share >= UP_FULL and e.gap is not None and e.gap < UP_GAP:
        out.parts.append(("market_up", softer * UP_SHARE * math.expm1(e.moved)))
    if out.parts or special or not known or not seen:
        return out
    cuts = []
    if price and share <= DIP_FULL and price / base - 1 < -DIP:
        cuts.append(("dip", price / base - 1 + DIP))
    if e.moved < -MOVED and share <= MOVED_FULL and e.gap is not None:
        cuts.append(("market_down", max(math.expm1(e.moved), -max(0.0, math.log1p(e.gap) + SLACK))))
    if e.gap is not None and every <= NEVER * nights:
        cuts.append(("dear", min(0.0, DEAR - math.log1p(e.gap))))
    why, cut = min(cuts, key=lambda c: c[1], default=("", 0.0))
    cut = max(-CUT_MOST, cut) * softer * (1 - WAIT * max(0.0, min(1.0, (lead - EARLY) / (LATEST - EARLY))))
    if cut < 0:
        out.parts.append((why, cut))
    return out


def reason(p: Plan, e: Evidence, m: Market, action: str, own: float | None, compared: bool, weekend: bool) -> tuple[str, str]:
    """(senaryo kodu, otelcinin okuyacağı başlık)."""
    if p.wrong:
        return "wrong_price", f"Bu gecenin fiyatını kontrol edin: €{own:.0f}, alışılmış fiyatınız €{p.base:.0f}"
    if p.full:
        return "type_full", f"{'Bu oda tipi' if e.by_type else 'Bağlı odalarınızın hepsi'} bu gece dolu ya da satışa kapalı: fiyatınıza dokunmayın"
    (full, seen), (_, nights) = e.alike, e.all
    kind = "hafta sonu" if weekend else "hafta içi"
    filled = f"son {seen} {kind} gecesinin {full} tanesinde {'bu oda tipi doldu' if e.by_type else 'bağlı odalarınızın hepsi doldu'}"
    if not full:
        filled = f"{'bu oda tipi' if e.by_type else 'otel'} son {seen} {kind} gecesinde hiç dolmadı"
    if not e.calendar:
        filled = "doluluğunuz girilmedi" if e.average is None else f"odalarınızın ortalama %{e.average * 100:.0f}'i dolu"
    parts = dict(p.parts)
    lead = next(iter(parts), None)
    if action == "hold" and lead and abs(p.rise) >= 0.03:
        return lead, f"Fiyatınız yerinde: {_why(lead, m, e, p, filled)}"
    if action != "hold" and lead and (p.rise > 0) == (action in ("raise", "set")):
        return lead, _why(lead, m, e, p, filled)[:1].upper() + _why(lead, m, e, p, filled)[1:]
    if action == "lower":
        return "eased", "Zammın nedeni geçti: kendi fiyatınıza dönün" if not lead else f"Sıkışma hafifledi: {_why(lead, m, e, p, filled)}"
    if action == "raise":
        return "recovered", "İndirimin nedeni geçti: kendi fiyatınıza dönün" if not lead else f"İndirimin nedeni zayıfladı: {_why(lead, m, e, p, filled)}"
    if not compared:
        return "no_comp", "Kıyas için yeterli rakip fiyatı yok: fiyatınızı koruyun"
    if e.partial:
        return "few_rooms", "Bağlı takvimler odalarınızın yarısından azını gösteriyor: indirim önerilmez. Bu gece pazarda sıkışma yok"
    if nights < ENOUGH:
        return "watching", f"Takviminiz {nights} gecedir izleniyor; {ENOUGH} gece dolmadan indirim önerilmez. Bu gece pazarda sıkışma yok"
    if not e.calendar and e.average is None:
        return "no_average", "Fiyatınızı koruyun: pazarda sıkışma yok. Ortalama doluluğunuzu girerseniz indirim de önerilir"
    return "steady", f"Fiyatınızı koruyun: pazarda sıkışma yok, {filled}"


def _why(key: str, m: Market, e: Evidence, p: Plan, filled: str) -> str:
    if key == "squeeze":
        why = [f"{m.known} rakibin {m.gone} tanesi satışta görünmüyor"] if m.gone >= SOLD_OUT else []
        if m.move >= 0.03 or not why:
            why.append(f"rakipler alışılmış fiyatlarının %{m.move * 100:.0f} üzerinde")
        return "pazar bu gece sıkışık: " + ", ".join(why)
    if key == "often":
        return f"{filled}: fiyatınız düşük kalıyor"
    if key == "market_up":
        return f"rakipler son haftalarda size göre %{math.expm1(e.moved) * 100:.0f} pahalandı ve {filled}"
    if key == "market_down":
        return f"rakipler son haftalarda size göre %{-math.expm1(e.moved) * 100:.0f} ucuzladı ve {filled}"
    if key == "dear":
        never = f"son {e.all[1]} gecenin {f'yalnız {e.all[0]} tanesinde doldunuz' if e.all[0] else 'hiçbirinde dolmadınız'}"
        return f"puanı size benzeyen otellerden yaklaşık %{e.gap * 100:.0f} pahalısınız ve {never if e.calendar else filled}"
    return f"rakipler bu gece alışılmış fiyatlarının %{max(0.0, -m.move) * 100:.0f} altında ve {filled}" if m.move <= -0.03 else f"fiyatınız bu gece pazarın üstünde ve {filled}"


# ------------------------------------------------------------------------------------------------ saklama
def last_notes(db: Session, room_ids: list[int], start: date, end: date, as_of: date) -> dict[tuple[int, date], dict]:
    """(oda, gece) → o gecenin as_of gününe kadarki son önerisinde saklanan not."""
    newest = (select(PriceSuggestion.room_type_id, PriceSuggestion.stay_date, func.max(PriceSuggestion.id).label("id"))
              .where(PriceSuggestion.room_type_id.in_(room_ids or [0]), PriceSuggestion.stay_date.between(start, end),
                     PriceSuggestion.created_at < datetime.combine(as_of + timedelta(days=1), time(), tzinfo=timezone.utc))
              .group_by(PriceSuggestion.room_type_id, PriceSuggestion.stay_date).subquery())
    rows = db.execute(select(PriceSuggestion.room_type_id, PriceSuggestion.stay_date, PriceSuggestion.rationale).join(newest, newest.c.id == PriceSuggestion.id))
    return {(r, d): n for r, d, why in rows if (n := (why or {}).get("calendar"))}
