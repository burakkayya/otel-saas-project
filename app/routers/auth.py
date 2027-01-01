"""Giriş, çıkış, kayıt (otel eşleştirmeli) ve parola sıfırlama ekranları."""
from __future__ import annotations

import re

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Hotel, Plan, User, utcnow
from app.security import (
    hash_password,
    login_limiter,
    make_reset_token,
    password_problems,
    read_reset_token,
    reset_limiter,
    verify_password,
)
from app.services import mail
from app.services.onboarding import complete_registration, find_candidates, first_scan, search_source
from app.services.regions import ALL_PROVINCES, SCAN_CITIES
from app.web import audit, csrf_protect, current_user, redirect, render, sign_in, sign_out

router = APIRouter()
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _safe_next(url: str | None, default: str) -> str:
    if url and url.startswith("/") and not url.startswith("//"):
        return url
    return default


def home_for(user: User) -> str:
    return "/admin" if user.role == "admin" else "/panel"


def sign_in_error(db: Session, request: Request, email: str, password: str) -> tuple[User | None, int, str]:
    """Site ve uygulama girişinin ortak denetimi: (kullanıcı, 200, "") ya da (None, durum kodu, hata metni)."""
    email = email.lower().strip()
    key = f"{request.client.host if request.client else '-'}:{email}"
    if login_limiter.is_blocked(key):
        return None, 429, "Çok fazla başarısız deneme. Lütfen 5 dakika sonra tekrar deneyin."
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        login_limiter.register_failure(key)
        return None, 401, "E-posta veya parola hatalı."
    login_limiter.reset(key)
    return user, 200, ""


@router.get("/giris")
def login_page(request: Request, next: str | None = None, user: User | None = Depends(current_user)):
    if user:
        return redirect(home_for(user))
    return render(request, "public/login.html", next=next or "", email="")


@router.post("/giris", dependencies=[Depends(csrf_protect)])
def login(request: Request, email: str = Form(...), password: str = Form(...), next: str = Form(""),
          db: Session = Depends(get_db)):
    user, status, error = sign_in_error(db, request, email, password)
    if user is None:
        return render(request, "public/login.html", status_code=status, next=next, email=email.lower().strip(), error=error)
    request.session.clear()
    sign_in(request, user)
    user.last_login_at = utcnow()
    audit(db, request, user, "login", "user", user.id)
    db.commit()
    return redirect(_safe_next(next, home_for(user)))


@router.post("/cikis", dependencies=[Depends(csrf_protect)])
def logout(request: Request, db: Session = Depends(get_db)):
    sign_out(request, db)
    return redirect("/giris", request, "Oturumunuz kapatıldı.", "info")


def _register_ctx(db: Session, **extra) -> dict:
    plans = list(db.execute(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order)).scalars())
    return {"plans": plans, "provinces": ALL_PROVINCES, "districts": SCAN_CITIES, **extra}


@router.get("/kayit")
def register_page(request: Request, otel: str | None = None, il: str | None = None, ilce: str | None = None, db: Session = Depends(get_db),
                  user: User | None = Depends(current_user)):
    if user:
        return redirect(home_for(user))
    form = request.session.get("pending_registration") or {}
    if otel and otel.strip():  # tanıtım sayfasındaki "otelinizin adı" kutusundan gelen ön doldurma
        form = {**form, "hotel_name": otel.strip()[:120]}
        if il in ALL_PROVINCES:  # ücretsiz rapordan gelen: yeri de biliniyor
            form.update(province=il, district=(ilce or "").strip()[:80])
    return render(request, "public/register.html", form=form, errors=[], **_register_ctx(db))


@router.post("/kayit", dependencies=[Depends(csrf_protect)])
def register(
    request: Request,
    hotel_name: str = Form(...), address: str = Form(""), province: str = Form(...), district: str = Form(""),
    star_rating: str = Form(""), full_name: str = Form(...), email: str = Form(...),
    room_count: str = Form(""), kvkk: str = Form(""), db: Session = Depends(get_db),
):
    form = {"hotel_name": hotel_name.strip(), "address": address.strip(), "province": province, "district": district,
            "star_rating": star_rating, "full_name": full_name.strip(), "email": email.lower().strip(),
            "room_count": room_count.strip()}
    errors = []
    if len(form["hotel_name"]) < 3:
        errors.append("Otel adı en az 3 karakter olmalı.")
    if province not in ALL_PROVINCES:
        errors.append("Listeden bir il seçin.")
    if not EMAIL_RE.match(form["email"]):
        errors.append("Geçerli bir e-posta adresi girin.")
    elif db.execute(select(User).where(User.email == form["email"])).scalar_one_or_none():
        errors.append("Bu e-posta adresiyle kayıtlı bir hesap zaten var.")
    if len(form["full_name"]) < 3:
        errors.append("Yetkili adı soyadı gerekli.")
    if not kvkk:
        errors.append("KVKK aydınlatma metnini onaylamanız gerekiyor.")
    if not form["room_count"].isdigit() or not 1 <= int(form["room_count"]) <= 5000:
        errors.append("Oda sayınızı girin.")
    if errors:
        return render(request, "public/register.html", status_code=422, form=form, errors=errors, **_register_ctx(db))
    request.session["pending_registration"] = form
    # Parola çerez tabanlı oturumda tutulmaz; ikinci adımda (eşleştirme) belirlenir.
    return redirect("/kayit/eslestir")


@router.get("/kayit/eslestir")
def match_page(request: Request, db: Session = Depends(get_db)):
    form = request.session.get("pending_registration")
    if not form:
        return redirect("/kayit")
    if not form.get("searched"):  # sayfa yenilenince yeniden aranmaz
        search_source(db, form["hotel_name"], form["province"], form.get("district") or None)
        request.session["pending_registration"] = {**form, "searched": True}
    cands = find_candidates(db, form["hotel_name"], form["province"], form.get("district") or None)
    return render(request, "public/register_match.html", form=form, candidates=cands, errors=[])


@router.post("/kayit/tamamla", dependencies=[Depends(csrf_protect)])
def complete(request: Request, background: BackgroundTasks, hotel_choice: str = Form(...), password: str = Form(...),
             password2: str = Form(...), db: Session = Depends(get_db)):
    form = request.session.get("pending_registration")
    if not form:
        return redirect("/kayit")
    errors = password_problems(password)
    if password != password2:
        errors.append("Parolalar eşleşmiyor.")
    if db.execute(select(User).where(User.email == form["email"])).scalar_one_or_none():
        errors.append("Bu e-posta adresiyle kayıtlı bir hesap zaten var.")
    hotel_id = None
    if hotel_choice != "new":
        try:
            hotel_id = int(hotel_choice)
        except ValueError:
            errors.append("Geçersiz otel seçimi.")
        else:
            h = db.get(Hotel, hotel_id)
            if h is None or h.is_subscriber:
                errors.append("Bu otel kaydı başka bir hesaba bağlı.")
    if errors:
        cands = find_candidates(db, form["hotel_name"], form["province"], form.get("district") or None)
        return render(request, "public/register_match.html", status_code=422, form=form, candidates=cands, errors=errors)
    star = int(form["star_rating"]) if str(form.get("star_rating") or "").isdigit() else None
    user, hotel = complete_registration(
        db, full_name=form["full_name"], email=form["email"], password=password, room_count=int(form["room_count"]),
        hotel_id=hotel_id, hotel_name=form["hotel_name"], address=form["address"], province=form["province"],
        district=form.get("district") or None, star_rating=star,
    )
    audit(db, request, user, "register", "hotel", hotel.id, {"plan": hotel.active_subscription.plan.code, "rooms": hotel.room_count, "matched": bool(hotel_id)})
    db.commit()
    if not settings.is_demo:
        background.add_task(first_scan, hotel.id)
    request.session.clear()
    sign_in(request, user)
    return redirect("/panel/hos-geldiniz", request, f"Hesabınız oluşturuldu. {settings.trial_days} günlük deneme süreniz başladı!")


@router.get("/sifremi-unuttum")
def forgot_page(request: Request):
    return render(request, "public/forgot.html", sent=None)


@router.post("/sifremi-unuttum", dependencies=[Depends(csrf_protect)])
def forgot(request: Request, background: BackgroundTasks, email: str = Form(...), db: Session = Depends(get_db)):
    return render(request, "public/forgot.html", sent=request_reset(db, request, background, email))


def request_reset(db: Session, request: Request, background: BackgroundTasks, email: str) -> str:
    """Sıfırlama talebi. Hesap varlığı sızdırılmaz: her durumda aynı yanıt; gönderim arka planda (süre farkı oluşmasın)."""
    user = db.execute(select(User).where(User.email == email.lower().strip())).scalar_one_or_none()
    if user and not reset_limiter.is_blocked(user.email):
        reset_limiter.register_failure(user.email)
        audit(db, request, user, "password_reset_requested", "user", user.id)
        db.commit()
        link = f"{settings.public_url.rstrip('/')}/sifre-sifirla?t={make_reset_token(user.id, user.password_hash)}"
        background.add_task(mail.send, user.email, f"{settings.app_name}: parola sıfırlama",
                            f"Parolanızı yenilemek için bağlantı (1 saat geçerli):\n{link}\n\n"
                            "Bu isteği siz yapmadıysanız bu iletiyi yok sayın.")
    if mail.configured():
        return "Bu e-posta ile kayıtlı bir hesap varsa sıfırlama bağlantısı gönderildi. Bağlantı 1 saat geçerlidir."
    return "Sıfırlama talebiniz alındı. Bu e-posta ile kayıtlı bir hesap varsa destek ekibimiz sıfırlama bağlantısını size iletir."


def _reset_user(db: Session, token: str) -> User | None:
    def hash_of(uid: int):
        u = db.get(User, uid)
        return u.password_hash if u else None

    uid = read_reset_token(token, hash_of)
    return db.get(User, uid) if uid else None


@router.get("/sifre-sifirla")
def reset_page(request: Request, t: str = "", db: Session = Depends(get_db)):
    return render(request, "public/reset.html", token=t, valid=_reset_user(db, t) is not None, errors=[])


@router.post("/sifre-sifirla", dependencies=[Depends(csrf_protect)])
def reset_save(request: Request, t: str = Form(""), password: str = Form(""), db: Session = Depends(get_db)):
    user = _reset_user(db, t)
    errors = password_problems(password) if user else []
    if not user or errors:
        return render(request, "public/reset.html", status_code=422, token=t, valid=user is not None, errors=errors)
    user.password_hash = hash_password(password)
    audit(db, request, user, "password_reset", "user", user.id)
    db.commit()
    return redirect("/giris", request, "Parolanız yenilendi. Yeni parolanızla giriş yapabilirsiniz.")
