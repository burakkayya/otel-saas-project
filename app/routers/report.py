"""Ücretsiz fiyat raporu: otel adı -> doğru oteli seç -> 30 gecelik karşılaştırma. Üyelik ve kişisel veri istemez."""
from __future__ import annotations

from types import SimpleNamespace

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.routers.public import map_response
from app.security import report_limiter
from app.services import report, turkey_map
from app.services.analytics import rival_map
from app.services.regions import ALL_PROVINCES, SCAN_CITIES
from app.web import csrf_protect, current_user, redirect, render

router = APIRouter(prefix="/rapor")
MAP = (1400, 900)
FULL = "Bugünün ücretsiz raporları doldu. Yarın yeniden deneyin ya da hemen ücretsiz hesap açın."


def _form(request: Request, user: User | None, form: dict, errors: list[str], status: int = 200):
    return render(request, "public/report_start.html", status_code=status, user=user, form=form, errors=errors,
                  provinces=ALL_PROVINCES, districts=SCAN_CITIES)


def _area(data: dict) -> dict | None:
    points = [SimpleNamespace(competitor=SimpleNamespace(**r), rank=i, is_manual=False) for i, r in enumerate(data["rivals"], 1)]
    return rival_map(SimpleNamespace(**data["hotel"]), points)


@router.get("")
def start(request: Request, otel: str = "", user: User | None = Depends(current_user)):
    return _form(request, user, {"hotel_name": otel.strip()[:120]}, [])


@router.post("", dependencies=[Depends(csrf_protect)])
def search(request: Request, hotel_name: str = Form(""), province: str = Form(""), district: str = Form(""),
           user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    form = {"hotel_name": " ".join(hotel_name.split())[:120], "province": province, "district": report.tidy_district(province, district)}
    errors = []
    if len(form["hotel_name"]) < 3:
        errors.append("Otel adı en az 3 karakter olmalı.")
    if province not in ALL_PROVINCES:
        errors.append("Listeden bir il seçin.")
    if len(form["district"]) < 2:
        errors.append("İlçe ya da bölge yazın; rakiplerinizi orada arayacağız.")
    if errors:
        return _form(request, user, form, errors, 422)
    admin = user is not None and user.role == "admin"
    visitor = request.client.host if request.client else "-"
    if not admin:
        if report_limiter.is_blocked(visitor):
            return _form(request, user, form, ["Kısa sürede çok fazla arama yapıldı. Lütfen bir saat sonra yeniden deneyin."], 429)
        report_limiter.register_failure(visitor)
    request.session["report"] = {"form": form, "found": report.find_hotels(db, form["hotel_name"], province, form["district"], unlimited=admin)}
    return redirect("/rapor/sec")


@router.get("/sec")
def choose(request: Request, user: User | None = Depends(current_user)):
    pending = request.session.get("report")
    if not pending:
        return redirect("/rapor")
    return render(request, "public/report_pick.html", user=user, **pending)


@router.post("/hazirla", dependencies=[Depends(csrf_protect)])
def make(request: Request, background: BackgroundTasks, choice: int = Form(...),
         user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    pending = request.session.get("report")
    if not pending or not 0 <= choice < len(pending["found"]):
        return redirect("/rapor")
    hotel = pending["found"][choice]
    token, state = report.open_report(db, hotel, unlimited=user is not None and user.role == "admin")
    if state == "full":
        return _form(request, user, pending["form"], [FULL], 429)
    if state == "used":
        return render(request, "public/report_wait.html", status_code=403, user=user, data={"status": "used", "hotel": hotel})
    if state == "old":
        return redirect(f"/rapor/{token}", request, "Bu otelin ücretsiz raporu daha önce istenmişti; aynı raporu açtık.", "info")
    background.add_task(report.prepare, token)
    return redirect(f"/rapor/{token}")


def _load(db: Session, token: str) -> dict:
    data = report.load(db, token)
    if data is None:
        raise HTTPException(404)
    return data


@router.get("/{token}/harita.svg", include_in_schema=False)
def area_picture(token: str, db: Session = Depends(get_db)):
    data = _load(db, token)
    area = _area(data) if data["status"] == "ready" else None
    if area is None:
        raise HTTPException(404)
    return map_response(turkey_map.picture(data["hotel"]["lat"], data["hotel"]["lng"], round(area["scale"]), *MAP, "gun"), private=True)


@router.get("/{token}")
def show(token: str, request: Request, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    data = _load(db, token)
    if data["status"] != "ready":
        response = render(request, "public/report_wait.html", user=user, data=data)
    else:
        response = render(request, "public/report.html", user=user, data=data, token=token, area=_area(data), r=report.view(data))
    response.headers["X-Robots-Tag"] = "noindex"  # otel adları arama motorlarına düşmesin
    return response
