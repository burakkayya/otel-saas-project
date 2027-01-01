"""Oda sayısının doğrulanması, paketin ondan belirlenmesi ve aboneliğin kendiliğinden yenilenmesi."""
import smtplib
import time as time_
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import delete, select

from app.models import AppSetting, Hotel, IcalFeed, Invoice, Notification, Plan, Subscription
from app.services import billing, mail
from app.services.pipeline import run_job

START = date(2026, 10, 31)
END = START + timedelta(days=60)


@pytest.fixture
def trial(db):
    """12 odalı, 60 günlük denemede bir otel."""
    hotel = Hotel(name="Fatura Test Oteli", province="Muğla", district="Bodrum", room_count=12, is_subscriber=True)
    db.add(hotel)
    db.flush()
    plan = db.execute(select(Plan).where(Plan.code == "baslangic")).scalar_one()
    sub = Subscription(hotel=hotel, plan=plan, status="trial", started_at=START, renews_at=END)
    db.add(sub)
    db.flush()
    yield sub  # kaydedilmez: db oturumu testten sonra geri alınır


@pytest.fixture
def step(db, monkeypatch, trial):
    """Yalnız bu aboneliği işleyen günlük tur; bildirimler o günün tarihiyle yazılır."""
    for s in db.execute(select(Subscription).where(Subscription.id != trial.id)).scalars():
        s.renews_at = None
    db.flush()

    def run(day: date) -> dict:
        n = billing.run(db, day)
        for note in db.execute(select(Notification).where(Notification.hotel_id == trial.hotel_id)).scalars():
            if note.created_at.replace(tzinfo=timezone.utc) > datetime(2026, 12, 1, tzinfo=timezone.utc) and not getattr(note, "_dated", False):
                note.created_at, note._dated = datetime.combine(day, time(9), tzinfo=timezone.utc), True
        db.flush()
        return n
    return run


def notes(db, sub):
    return list(db.execute(select(Notification).where(Notification.hotel_id == sub.hotel_id).order_by(Notification.id)).scalars())


def add_feeds(db, hotel, n, first=0, same=False):
    db.add_all(IcalFeed(hotel_id=hotel.id, label=f"Oda {i}", url=f"https://t.test/{hotel.id}-{i}.ics", units=1,
                        busy={(date(2027, 1, 1) + timedelta(days=(0 if same else i) + k)).isoformat(): "" for k in range(8)}) for i in range(first, first + n))
    db.flush()


def test_trial_turns_into_paid_period_after_two_notices(db, trial, step):
    assert sum(step(END - timedelta(days=15)).values()) == 0
    assert step(END - timedelta(days=14))["reminded"] == 1
    assert step(END - timedelta(days=13))["reminded"] == 0  # aynı hatırlatma ikinci kez gitmez
    assert step(END - timedelta(days=3))["reminded"] == 1
    assert trial.status == "trial" and not trial.invoices
    assert "€29 + KDV" in notes(db, trial)[0].body and "iptal" in notes(db, trial)[0].body
    assert step(END)["started"] == 1
    inv = trial.invoices[0]
    assert trial.status == "active" and trial.renews_at == billing.add_months(END, 1)
    assert (inv.period_start, inv.period_end, float(inv.amount_eur), inv.status) == (END, trial.renews_at - timedelta(days=1), 29, "open")
    assert sum(step(END).values()) == 0 and len(trial.invoices) == 1  # aynı gün ikinci tur yeni fatura açmaz


def test_no_paid_period_without_notice(db, trial, step):
    """Sistem kapalı kalıp haber gitmediyse ücret başlamaz, süre uzar."""
    assert step(END + timedelta(days=5))["started"] == 0
    assert trial.status == "trial" and trial.renews_at == END + timedelta(days=19) and not trial.invoices
    assert len(notes(db, trial)) == 1


def test_canceled_trial_is_never_billed(db, trial, step):
    step(END - timedelta(days=14))
    trial.status = "canceled"
    assert sum(step(END).values()) == 0 and not trial.invoices


def test_late_payment_stops_new_invoices_until_paid(db, trial, step):
    step(END - timedelta(days=14))
    step(END)
    assert step(END + timedelta(days=14))["late"] == 0
    assert step(END + timedelta(days=15))["late"] == 1 and trial.status == "past_due"
    assert sum(step(END + timedelta(days=45)).values()) == 0 and len(trial.invoices) == 1
    trial.invoices[0].status = "paid"
    billing.settle(trial, END + timedelta(days=45))
    assert trial.status == "active"
    assert step(END + timedelta(days=45))["renewed"] == 1 and len(trial.invoices) == 2


def test_long_outage_bills_only_the_current_month(db, trial, step):
    trial.status = "active"
    day = END + timedelta(days=200)
    assert step(day)["renewed"] == 1
    assert len(trial.invoices) == 1 and trial.invoices[0].period_start == day


def test_calendars_raise_room_count_and_plan(db, trial):
    hotel = trial.hotel
    add_feeds(db, hotel, 12)
    assert not billing.check_rooms(db, hotel) and billing.room_evidence(db, hotel)[1] == "Takvimle doğrulandı"
    add_feeds(db, hotel, 10, first=12)
    assert billing.check_rooms(db, hotel)
    assert hotel.room_count == 22 and trial.plan.code == "profesyonel"
    note = notes(db, trial)[-1]
    assert "22 oda" in note.body and "12 oda" in note.body and "€59" in note.body
    # yönetici baktı ve düzeltti: takvim sayısı artmadıkça geri yükselmez
    assert billing.set_rooms(db, hotel, 12, by_admin=True) and trial.plan.code == "baslangic"
    assert not billing.check_rooms(db, hotel) and hotel.room_count == 12
    add_feeds(db, hotel, 1, first=22)
    assert billing.check_rooms(db, hotel) and hotel.room_count == 23


def test_same_room_on_two_channels_counts_once(db, trial):
    add_feeds(db, trial.hotel, 5, same=True)
    assert billing.calendar_rooms(db, trial.hotel_id) == 1


def test_hotel_cannot_lower_its_own_plan(hotel_browser, db, demo_hotel):
    before, plan = demo_hotel.room_count, demo_hotel.active_subscription.plan_id
    form = {"strategy": "balanced", "tolerance_pct": "5", "floor_below_p25_pct": "10", "ceiling_margin_pct": "5"}
    try:
        demo_hotel.room_count = 30
        demo_hotel.active_subscription.plan = db.execute(select(Plan).where(Plan.code == "profesyonel")).scalar_one()
        db.commit()
        r = hotel_browser.post("/panel/ayarlar", {**form, "room_count": "10"})
        assert r.status_code == 422 and "biz kontrol edip" in r.text
        assert hotel_browser.post("/panel/ayarlar", {**form, "room_count": "55"}).status_code == 303
        db.expire_all()
        assert demo_hotel.room_count == 55 and demo_hotel.active_subscription.plan.code == "buyuk"
        assert "41–100 oda" in hotel_browser.get("/panel/abonelik").text
    finally:
        demo_hotel.room_count, demo_hotel.active_subscription.plan_id = before, plan
        db.commit()


def test_notice_is_mailed_when_smtp_is_set(db, demo_hotel, monkeypatch):
    sent = []
    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail, "send", lambda to, subject, body: sent.append((to, subject)) or True)
    assert billing.notify(db, demo_hotel, "Deneme bildirimi", "Metin")
    assert not billing.notify(db, demo_hotel, "Deneme bildirimi", "Metin")
    db.rollback()
    time_.sleep(0.2)
    assert sent == []  # geri alınan işlem için e-posta çıkmaz
    assert billing.notify(db, demo_hotel, "Deneme bildirimi", "Metin")
    db.commit()
    try:
        for _ in range(50):
            if sent:
                break
            time_.sleep(0.05)
        assert sent == [("otel@otelradar.local", "OtelRadar: Deneme bildirimi")]
    finally:
        db.execute(delete(Notification).where(Notification.title == "Deneme bildirimi"))
        db.commit()


def test_refused_mail_address_stays_out_of_the_log(monkeypatch, caplog):
    class Server:
        def __init__(self, *_, **__): ...
        def __enter__(self): return self
        def __exit__(self, *_): ...
        def starttls(self, **_): ...
        def send_message(self, msg): raise smtplib.SMTPRecipientsRefused({"ad@ornek.test": (550, b"yok")})

    monkeypatch.setattr(mail, "configured", lambda: True)
    monkeypatch.setattr(mail.smtplib, "SMTP", Server)
    monkeypatch.setattr(mail.settings, "smtp_from", "otelradar@ornek.test")
    monkeypatch.setattr(mail.settings, "smtp_port", 587)
    monkeypatch.setattr(mail.settings, "smtp_user", "")
    assert mail.send("ad@ornek.test", "Konu", "Metin") is False
    assert "550" in caplog.text and "ad@ornek.test" not in caplog.text


def test_paid_invoice_reactivates_from_admin(admin_browser, db):
    subs = db.execute(select(Subscription).where(Subscription.status == "active")).scalars()
    sub = next(s for s in subs if not billing._overdue(s, date.today()))  # başka gecikmiş faturası olmayan otel
    inv = Invoice(subscription_id=sub.id, number="INV-TEST-001", period_start=START, period_end=END, amount_eur=59, status="open", issued_at=START)
    sub.status = "past_due"
    db.add(inv)
    db.commit()
    try:
        admin_browser.post(f"/admin/faturalar/{inv.id}", {"status": "paid"})
        db.expire_all()
        assert db.get(Subscription, sub.id).status == "active"
    finally:
        db.delete(inv)
        db.commit()


def test_job_runs_and_keys_are_stored(db, demo_hotel):
    run = run_job(db, "billing")
    assert run.status == "success", run.message
    assert db.get(AppSetting, f"rooms_checked:{demo_hotel.id}") is None
