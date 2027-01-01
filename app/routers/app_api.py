"""Telefon uygulamasının veri servisi (/api/app/v1). Ekran verisi app_view'da, işlemler services/panel'de hazırlanır.

Oturum: girişte verilen anahtar "Authorization: Bearer …" başlığıyla gelir. Çerez kullanılmadığı için CSRF denetimi gerekmez."""
from __future__ import annotations

import gzip
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from starlette.middleware.gzip import GZipMiddleware

from app import app_view
from app.config import settings
from app.db import get_db
from app.models import CATEGORY_LABELS, AppSession, Hotel, IcalFeed, Notification, PriceSuggestion, RoomType, User, utcnow
from app.routers.auth import request_reset, sign_in_error
from app.security import password_stamp, verify_password
from app.services import panel
from app.services.analytics import latest_suggestions
from app.services.compset import build_compset, set_feedback
from app.services.pipeline import ensure_hotel_settings
from app.web import audit

log = logging.getLogger(__name__)
api = FastAPI(title=f"{settings.app_name} uygulama servisi", version="1", docs_url=None, redoc_url=None, openapi_url=None)
api.add_middleware(GZipMiddleware, minimum_size=1000)


@api.exception_handler(RequestValidationError)
async def _invalid(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Gönderilen bilgiler eksik ya da hatalı."}, status_code=422)


@api.exception_handler(panel.Refused)
async def _refused(request: Request, exc: panel.Refused):
    return JSONResponse({"detail": str(exc), "errors": exc.fields}, status_code=422)


@api.exception_handler(Exception)
async def _broken(request: Request, exc: Exception):  # pragma: no cover - savunma
    log.exception("Beklenmeyen hata: %s", request.url.path)
    return JSONResponse({"detail": "Sunucuda bir hata oluştu. Lütfen birkaç dakika sonra tekrar deneyin."}, status_code=500)


# --------------------------------------------------------------------------- oturum
class AppContext:
    def __init__(self, user: User, hotel: Hotel, session: AppSession):
        self.user, self.hotel, self.session = user, hotel, session


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _oldest() -> datetime:
    return utcnow() - timedelta(seconds=settings.app_session_max_age)


def signed_in(request: Request, db: Session = Depends(get_db)) -> AppContext:
    kind, _, token = request.headers.get("authorization", "").partition(" ")
    row = db.execute(select(AppSession).where(AppSession.token_hash == _hash(token))).scalar_one_or_none() if kind.lower() == "bearer" and token else None
    user = db.get(User, row.user_id) if row else None
    used = row.used_at.replace(tzinfo=row.used_at.tzinfo or timezone.utc) if row else None
    if user is None or used < _oldest() or not user.is_active or row.stamp != password_stamp(user.password_hash):
        if row:
            db.delete(row)
            db.commit()
        raise HTTPException(401, "Oturumunuz sona erdi. Lütfen yeniden giriş yapın.")
    hotel = db.get(Hotel, user.hotel_id) if user.role == "hotel" and user.hotel_id else None
    if hotel is None:
        raise HTTPException(403, "Hesabınız bir otele bağlı değil.")
    if utcnow() - used > timedelta(days=1):  # 30 gün son açılıştan sayılır
        row.used_at = utcnow()
        db.commit()
    return AppContext(user, hotel, row)


class SignIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


@api.post("/giris")
def sign_in(body: SignIn, request: Request, db: Session = Depends(get_db)):
    user, status, error = sign_in_error(db, request, body.email, body.password)
    if user is None:
        raise HTTPException(400 if status == 401 else status, error)  # 401 uygulamada "oturum bitti" demektir
    if user.role != "hotel" or not user.hotel_id:
        raise HTTPException(403, "Uygulama otel hesapları içindir. Bu hesapla siteden giriş yapın.")
    token = secrets.token_urlsafe(32)
    db.execute(delete(AppSession).where(AppSession.used_at < _oldest()))
    db.add(AppSession(token_hash=_hash(token), user_id=user.id, stamp=password_stamp(user.password_hash)))
    user.last_login_at = utcnow()
    audit(db, request, user, "login", "user", user.id, {"via": "app"})
    db.commit()
    return {"token": token, **app_view.state(db, user, db.get(Hotel, user.hotel_id))}


@api.post("/cikis", status_code=204)
def sign_out(request: Request, db: Session = Depends(get_db)):
    """Bitmiş oturumla da çağrılabilir: çıkış her zaman başarılıdır."""
    db.execute(delete(AppSession).where(AppSession.token_hash == _hash(request.headers.get("authorization", "").partition(" ")[2])))
    db.commit()


class Reset(BaseModel):
    email: str = Field(max_length=200)


@api.post("/parola-sifirla")
def forgot(body: Reset, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    return {"message": request_reset(db, request, background, body.email)}


@api.get("/yasal")
def legal():
    return app_view.legal_texts()


@api.get("/durum")
def state(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.state(db, c.user, c.hotel)


# --------------------------------------------------------------------------- bugün ve öneriler
@api.get("/bugun")
def today(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return {"state": app_view.state(db, c.user, c.hotel), **app_view.today(db, c.hotel)}


@api.get("/oneriler")
def suggestions(kategori: str | None = None, gun: int = Query(30, ge=7, le=90), sadece: str = "", c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.suggestions(db, c.hotel, kategori, gun, sadece == "onemli")


@api.get("/oneriler/{suggestion_id}")
def suggestion(suggestion_id: int, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    s = db.get(PriceSuggestion, suggestion_id)
    if s is None or s.room_type.hotel_id != c.hotel.id:
        raise HTTPException(404, "Bu öneri artık yok.")
    # Her hesaplama yeni kayıt açar: uygulamada açık kalan ya da eski listeden gelen kayıt yerine gecenin son önerisi gösterilir
    newest = latest_suggestions(db, [s.room_type_id], s.stay_date, s.stay_date)[(s.room_type_id, s.stay_date)]
    return app_view.suggestion(db, c.hotel, newest)


@api.post("/oneriler/yenile")
def regenerate(request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    n = panel.regenerate(db, c.hotel)
    audit(db, request, c.user, "suggestions_regenerated", "hotel", c.hotel.id, {"count": n})
    db.commit()
    return {"message": f"{n} öneri güncel ayarlarınızla yeniden hesaplandı."}


class Rooms(BaseModel):
    rooms: str = Field(max_length=10)


@api.post("/doluluk")
def average_rooms(body: Rooms, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    n = panel.set_average_rooms(db, c.hotel, body.rooms)
    audit(db, request, c.user, "average_rooms", "hotel", c.hotel.id, {"rooms": n})
    db.commit()
    return {"message": "Kaydedildi. Öneriler doluluğunuza göre yenilendi."}


# --------------------------------------------------------------------------- pazar
@api.get("/pazar")
def market(gun: int = Query(14, ge=7, le=30), c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.market(db, c.hotel, gun)


@api.get("/talep")
def demand(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.demand(db, c.hotel)


@api.get("/rakipler")
def rivals(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.rivals(db, c.hotel)


@api.get("/rakipler/harita.svg")
def rival_map(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    svg = app_view.rival_map_svg(db, c.hotel)
    if svg is None:
        raise HTTPException(404, "Harita çizilemedi.")
    return Response(gzip.decompress(svg), media_type="image/svg+xml")  # ara katman yeniden sıkıştırır


class Rival(BaseModel):
    id: int


@api.post("/rakipler")
def rival_add(body: Rival, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    comp = db.get(Hotel, body.id)
    try:
        panel.add_rival(db, c.hotel, comp)
    except LookupError as exc:
        raise HTTPException(400, "Bu otel rakip olarak eklenemez.") from exc
    audit(db, request, c.user, "competitor_added", "hotel", comp.id)
    db.commit()
    return {"message": f"{comp.name} rakip setinize eklendi."}


@api.post("/rakipler/yenile")
def rivals_rebuild(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    build_compset(db, c.hotel)
    db.commit()
    return {"message": "Rakip seti yeniden hesaplandı. Elle eklediğiniz rakipler korundu."}


class Verdict(BaseModel):
    verdict: str = Field(pattern="^(confirmed|rejected)$")


@api.post("/rakipler/{competitor_id}/karar")
def rival_verdict(competitor_id: int, body: Verdict, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    if competitor_id not in {r.competitor_hotel_id for r in panel.competitor_rows(db, c.hotel)}:
        raise HTTPException(404, "Bu otel rakip setinizde yok.")
    set_feedback(db, c.hotel.id, competitor_id, body.verdict)
    audit(db, request, c.user, f"competitor_{body.verdict}", "hotel", competitor_id)
    db.commit()
    return {"message": "Rakip onaylandı." if body.verdict == "confirmed" else "Rakip setten çıkarıldı ve bir daha önerilmeyecek."}


# --------------------------------------------------------------------------- sonuçlar
@api.get("/etki")
def performance(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.performance(db, c.hotel)


@api.get("/gecmis-test")
def backtest(gun: int = Query(45, ge=14, le=90), oncul: int = Query(7, ge=1, le=30), c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.backtest(db, c.hotel, gun, oncul)


@api.get("/raporlar")
def reports(c: AppContext = Depends(signed_in)):
    return {"reports": app_view.REPORTS}


@api.get("/raporlar/{name}")
def report(name: str, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    text = app_view.report(db, c.hotel, name)
    if text is None:
        raise HTTPException(404, "Bu rapor yok.")
    return Response(text, media_type="text/csv; charset=utf-8")


# --------------------------------------------------------------------------- ayarlar
@api.get("/ayarlar")
def settings_get(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    form = app_view.settings_form(db, c.hotel)
    db.commit()
    return form


class SettingsForm(BaseModel):
    values: dict[str, str]


@api.post("/ayarlar")
def settings_save(body: SettingsForm, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    if c.hotel.room_count and not body.values.get("room_count", "1").strip():
        raise panel.Refused("Toplam oda sayınızı yazın.", fields={"room_count": "Toplam oda sayınızı yazın."})
    # Uygulama yalnız değiştirilen alanları gönderir; ötekiler şu anki değerinde kalır
    values = {**app_view.settings_form(db, c.hotel)["values"], **body.values}
    message = panel.save_settings(db, c.hotel, {k: v[:50] for k, v in values.items() if k in panel.SETTINGS_FIELDS})
    audit(db, request, c.user, "settings_updated", "hotel", c.hotel.id)
    db.commit()
    return {"message": message}


class Calendars(BaseModel):
    label: str = Field("", max_length=200)
    url: str = Field(max_length=70000)
    units: int = Field(1, ge=1, le=500)


@api.post("/takvimler")
def calendars_add(body: Calendars, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    added, message, _, failed = panel.add_calendars(db, c.hotel, body.label, body.url, body.units)
    if not added:
        raise panel.Refused(message)
    audit(db, request, c.user, "calendar_added", "hotel", c.hotel.id, {"count": added})
    db.commit()
    return {"message": message, "failed": failed}


class TypeCalendar(BaseModel):
    room_type: int | None = None  # None: tip listede yok, new_room adıyla eklenir
    new_room: str = Field("", max_length=200)
    url: str = Field(max_length=2000)
    rooms: str = Field(max_length=10)


@api.post("/takvimler/oda-tipi")
def type_calendar_add(body: TypeCalendar, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    rooms = int(body.rooms) if body.rooms.strip().isdecimal() else 0
    try:
        added, message, _, _ = panel.add_type_calendar(db, c.hotel, body.room_type, body.new_room, body.url, rooms)
    except LookupError as exc:
        raise HTTPException(404, "Bu oda tipi artık yok.") from exc
    if not added:
        raise panel.Refused(message)
    audit(db, request, c.user, "calendar_added", "hotel", c.hotel.id, {"count": added})
    db.commit()
    return {"message": message}


@api.delete("/takvimler/{feed_id}")
def calendar_remove(feed_id: int, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    feed = db.get(IcalFeed, feed_id)
    if feed is None or feed.hotel_id != c.hotel.id:
        raise HTTPException(404, "Bu takvim zaten kaldırılmış.")
    db.delete(feed)
    audit(db, request, c.user, "calendar_removed", "hotel", c.hotel.id)
    db.commit()
    return {"message": "Takvim kaldırıldı."}


class Switch(BaseModel):
    on: bool


@api.post("/olcum")
def measuring(body: Switch, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    message = panel.set_measuring(db, c.hotel, body.on)
    audit(db, request, c.user, "measuring_on" if body.on else "measuring_off", "hotel", c.hotel.id)
    db.commit()
    return {"message": message}


@api.get("/oda-tipleri")
def room_types(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.room_types(db, c.hotel)


class Category(BaseModel):
    category: str


@api.post("/oda-tipleri/{room_id}")
def room_type_save(room_id: int, body: Category, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    rt = db.get(RoomType, room_id)
    if rt is None or rt.hotel_id != c.hotel.id:
        raise HTTPException(404, "Bu oda tipi artık yok.")
    try:
        old = panel.set_room_category(rt, body.category)
    except LookupError as exc:
        raise HTTPException(400, "Listeden bir basamak seçin.") from exc
    audit(db, request, c.user, "room_type_mapped", "room_type", rt.id, {"from": old, "to": body.category})
    db.commit()
    return {"message": f"“{rt.raw_name}” {CATEGORY_LABELS[body.category]} olarak eşlendi."}


# --------------------------------------------------------------------------- abonelik ve hesap
@api.get("/abonelik")
def subscription(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return app_view.subscription(db, c.hotel)


@api.post("/abonelik/iptal")
def cancel(request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    try:
        sub_id = panel.cancel_subscription(c.hotel)
    except LookupError as exc:
        raise HTTPException(400, "İptal edilecek etkin bir abonelik yok.") from exc
    audit(db, request, c.user, "subscription_canceled", "subscription", sub_id)
    db.commit()
    return {"message": "Aboneliğiniz iptal edildi. Verileriniz 30 gün saklanır."}


class Account(BaseModel):
    full_name: str = Field(max_length=200)
    current_password: str = Field("", max_length=200)
    new_password: str = Field("", max_length=200)


@api.post("/hesap")
def account_save(body: Account, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    if panel.save_account(c.user, body.full_name, body.current_password, body.new_password):
        c.session.stamp = password_stamp(c.user.password_hash)  # bu telefon açık kalır, öbür cihazlar çıkar
        audit(db, request, c.user, "password_changed", "user", c.user.id)
    db.commit()
    return {"message": "Hesap bilgileriniz güncellendi.", **app_view.state(db, c.user, c.hotel)}


class Password(BaseModel):
    password: str = Field(max_length=200)


@api.post("/hesap/sil")
def account_delete(body: Password, request: Request, c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    if not verify_password(body.password, c.user.password_hash):
        raise panel.Refused("Parola hatalı.", fields={"password": "Parola hatalı."})
    audit(db, None, c.user, "account_deleted", "user", c.user.id)
    panel.delete_account(db, c.user, c.hotel)
    db.commit()
    return {"message": "Hesabınız silindi."}


# --------------------------------------------------------------------------- bildirimler ve kurulum
@api.get("/bildirimler")
def notifications(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    return {"notes": app_view.notifications(db, c.hotel)}


@api.post("/bildirimler/okundu")
def notifications_read(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.hotel_id == c.hotel.id).values(is_read=True))
    db.commit()
    return {"message": "Tüm bildirimler okundu."}


@api.get("/kurulum")
def onboarding(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    steps = app_view.onboarding(db, c.hotel)
    db.commit()
    return steps


@api.post("/kurulum")
def onboarding_done(c: AppContext = Depends(signed_in), db: Session = Depends(get_db)):
    ensure_hotel_settings(db, c.hotel).onboarding_done = True
    db.commit()
    return {"message": "Kurulum tamamlandı. İyi satışlar!"}
