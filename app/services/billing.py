"""Abonelik: oda sayısının doğrulanması, paketin ondan belirlenmesi ve dönemlerin kendiliğinden yenilenmesi.

Ödeme altyapısı yoktur: yenileme bir fatura kaydı açar, tahsilatı yönetici işler (Yönetim → Faturalar).
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AppSetting, Hotel, Invoice, Notification, Plan, Subscription, User
from app.services import ical, mail

ROOM_PLANS = ((15, "baslangic"), (40, "profesyonel"), (100, "buyuk"))  # en çok oda, paket kodu; üstü "resort"
REMIND_DAYS = (14, 3)  # ücretsiz dönem bitmeden kaç gün önce haber verilir
NOTICE_DAYS = 3        # haber verilmeden (en az bu kadar gün önce) ücretli döneme geçilmez
DUE_DAYS = 14          # faturanın ödeme süresi


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    first = date(d.year + y, m + 1, 1)
    last = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    return min(first + timedelta(days=d.day - 1), last)


# --------------------------------------------------------------------------- oda sayısı ve paket
def plan_for_rooms(rooms: int | None) -> str:
    """Oda sayısına uyan paketin kodu; sayı bilinmiyorsa orta paket."""
    if not rooms:
        return "profesyonel"
    return next((code for top, code in ROOM_PLANS if rooms <= top), "resort")


def calendar_rooms(db: Session, hotel_id: int) -> int:
    """Bağlı takvimlerin gösterdiği oda sayısı. Aynı oda iki satış kanalından bağlandıysa (dolu geceleri birebir aynı) bir kez sayılır;
    hem tek bağlantıyla hem oda oda bağlanan oda tipinde büyük olan sayı geçerlidir."""
    seen: set[tuple] = set()
    rooms, whole, single = 0, {}, {}
    for f in ical.feeds_for(db, hotel_id):
        if f.room and f.room.whole:
            whole[f.room.room_type_id] = max(whole.get(f.room.room_type_id, 0), f.units)
            continue
        key = (f.units, *sorted(f.busy or {}))
        if len(key) > 5 and key in seen:
            continue
        seen.add(key)
        if f.room:
            single[f.room.room_type_id] = single.get(f.room.room_type_id, 0) + f.units
        else:
            rooms += f.units
    return rooms + sum(max(whole.get(r, 0), single.get(r, 0)) for r in whole.keys() | single.keys())


def _checked_key(hotel_id: int) -> str:
    return f"rooms_checked:{hotel_id}"


def set_rooms(db: Session, hotel: Hotel, rooms: int, by_admin: bool = False) -> bool:
    """Oda sayısını yazar, paket aralığı değiştiyse paketi de değiştirir. Paket değiştiyse True.

    Fiyat fatura açılırken paketten okunur; değişiklik bu yüzden bir sonraki faturada geçerli olur."""
    before, hotel.room_count = plan_for_rooms(hotel.room_count) if hotel.room_count else None, rooms
    if by_admin:  # yönetici baktı: takvimler bundan sonra artmadıkça sayı kendiliğinden değişmez
        key, count = _checked_key(hotel.id), calendar_rooms(db, hotel.id)
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=count))
        else:
            row.value = count
    sub, code = hotel.active_subscription, plan_for_rooms(rooms)
    if sub is None or code == before or code == sub.plan.code:
        return False
    plan = db.execute(select(Plan).where(Plan.code == code, Plan.is_active.is_(True))).scalar_one_or_none()
    if plan is None:
        return False
    sub.plan = plan
    db.flush()
    return True


def check_rooms(db: Session, hotel: Hotel) -> bool:
    """Takvimler bildirilenden çok oda gösteriyorsa oda sayısını yükseltir ve otele haber verir."""
    rooms = calendar_rooms(db, hotel.id)
    row = db.get(AppSetting, _checked_key(hotel.id))
    if rooms <= max(hotel.room_count or 0, int(row.value) if row else 0):
        return False
    told = hotel.room_count
    changed = set_rooms(db, hotel, rooms)
    if told:
        sub = hotel.active_subscription
        body = f"Bağladığınız takvimler {rooms} oda gösteriyor, kayıtta {told} oda vardı. Oda sayınızı {rooms} olarak güncelledik."
        if changed and sub:
            body += (f" Paketiniz {sub.plan.name} oldu; {'ücretsiz dönemden sonra' if sub.status == 'trial' else 'bir sonraki faturadan başlayarak'} "
                     f"aylık €{sub.plan.monthly_price_eur:.0f} + KDV.")
        notify(db, hotel, "Oda sayınız güncellendi", body + " Yanlışsa bize yazın.", "warning")
    return True


def room_evidence(db: Session, hotel: Hotel) -> tuple[str, str]:
    """(rozet türü, metin): oda sayısı neye dayanıyor? Yönetim ekranında gösterilir."""
    rooms = calendar_rooms(db, hotel.id)
    if not hotel.room_count:
        return "warn", "Oda sayısı girilmedi"
    if rooms >= hotel.room_count:
        return "good", "Takvimle doğrulandı"
    return ("info", f"Takvimde {rooms} oda") if rooms else ("warn", "Yalnız beyan")


# --------------------------------------------------------------------------- dönem yenileme
def notify(db: Session, hotel: Hotel, title: str, body: str, level: str = "info") -> bool:
    """Panele bildirim, SMTP ayarlıysa otelin yetkililerine e-posta. Aynı başlık ikinci kez gönderilmez."""
    if db.execute(select(Notification.id).where(Notification.hotel_id == hotel.id, Notification.title == title,
                                                Notification.body == body)).first():
        return False
    db.add(Notification(hotel_id=hotel.id, title=title, body=body, level=level, link="/panel/abonelik"))
    db.flush()
    if mail.configured():
        emails = db.execute(select(User.email).where(User.hotel_id == hotel.id, User.is_active.is_(True))).scalars()
        mail.after_commit(db, [(email, f"{settings.app_name}: {title}", f"{body}\n\n{settings.public_url}/panel/abonelik") for email in emails])
    return True


def _remind(db: Session, sub: Subscription, today: date) -> bool:
    left = (sub.renews_at - today).days
    stage = next((d for d in sorted(REMIND_DAYS) if left <= d), None)
    if stage is None:
        return False
    when = f"{sub.renews_at:%d.%m.%Y}"
    title = f"Ücretsiz döneminiz {when} günü bitiyor" + (" (son hatırlatma)" if stage == min(REMIND_DAYS) else "")
    body = (f"{when} gününden başlayarak {sub.plan.name} paketiniz aylık €{sub.plan.monthly_price_eur:.0f} + KDV ile devam eder. "
            "Devam etmek istemezseniz o güne kadar Abonelik ekranından iptal edin; ücret çıkmaz.")
    return notify(db, sub.hotel, title, body, "warning")


def _warned(db: Session, sub: Subscription, today: date) -> bool:
    """Bu bitiş günü için en az NOTICE_DAYS gün önce haber verilmiş mi?"""
    title = f"Ücretsiz döneminiz {sub.renews_at:%d.%m.%Y} günü bitiyor"
    sent = db.execute(select(Notification.created_at).where(
        Notification.hotel_id == sub.hotel_id, Notification.title.startswith(title)).order_by(Notification.created_at)).scalars().first()
    return sent is not None and (today - sent.date()).days >= NOTICE_DAYS


def _open_invoice(db: Session, sub: Subscription, start: date, today: date) -> Invoice:
    numbers = set(db.execute(select(Invoice.number).where(Invoice.number.startswith(f"INV-{sub.hotel_id:04d}-"))).scalars())
    n = len(numbers) + 1
    while f"INV-{sub.hotel_id:04d}-{n:03d}" in numbers:
        n += 1
    inv = Invoice(number=f"INV-{sub.hotel_id:04d}-{n:03d}", period_start=start, period_end=add_months(start, 1) - timedelta(days=1),
                  amount_eur=sub.plan.monthly_price_eur, status="open", issued_at=today)
    sub.invoices.append(inv)
    sub.renews_at = add_months(start, 1)
    db.flush()
    return inv


def _overdue(sub: Subscription, today: date) -> bool:
    return any(i.status in ("open", "failed") and (today - i.issued_at).days > DUE_DAYS for i in sub.invoices)


def settle(sub: Subscription, today: date) -> None:
    """Gecikmiş faturası kalmayan abonelik yeniden aktif olur."""
    if sub.status == "past_due" and not _overdue(sub, today):
        sub.status = "active"


def run(db: Session, today: date) -> dict[str, int]:
    """Günlük tur: hatırlat, süresi dolanı yenile, ödemesi gecikeni işaretle."""
    n = {"reminded": 0, "started": 0, "renewed": 0, "late": 0}
    db.flush()  # aynı oturumda az önce iptal edilen ya da ödenen abonelik eski haliyle okunmasın
    subs = db.execute(select(Subscription).where(Subscription.status.in_(("trial", "active")),
                                                 Subscription.renews_at.is_not(None))).scalars()
    for sub in list(subs):
        if sub.status == "active" and _overdue(sub, today):  # ödeme gelmeden yeni fatura açılmaz
            sub.status = "past_due"
            notify(db, sub.hotel, "Ödemeniz gecikti", f"Faturanızın ödeme süresi {today:%d.%m.%Y} itibarıyla geçti. Önerileriniz sürüyor; "
                   "ödeme için bizimle iletişime geçin.", "warning")
            n["late"] += 1
            continue
        if sub.renews_at > today:
            n["reminded"] += sub.status == "trial" and _remind(db, sub, today)
            continue
        if sub.status == "trial" and not _warned(db, sub, today):  # sistem kapalı kalmış olabilir: habersiz ücret başlamaz
            sub.renews_at = today + timedelta(days=max(REMIND_DAYS))
            n["reminded"] += _remind(db, sub, today)
            continue
        # Uzun aradan sonra geçmiş aylar topluca faturalanmaz
        start = sub.renews_at if today < add_months(sub.renews_at, 1) else today
        n["started" if sub.status == "trial" else "renewed"] += 1
        sub.status = "active"
        inv = _open_invoice(db, sub, start, today)
        notify(db, sub.hotel, f"Yeni dönem başladı: {inv.number}",
               f"{sub.plan.name} paketi, {inv.period_start:%d.%m.%Y} – {inv.period_end:%d.%m.%Y}: €{inv.amount_eur:.0f} + KDV. "
               f"Son ödeme {today + timedelta(days=DUE_DAYS):%d.%m.%Y}.")
    db.flush()
    return n
