"""Herkese açık sayfalar: tanıtım, paketler, yasal metinler, sağlık kontrolü."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import Plan, User
from app.services import legal as texts
from app.services import samples, turkey_map
from app.web import current_user, render

router = APIRouter()


def map_response(svg_gz: bytes, private: bool = False) -> Response:
    """Sıkıştırılmış harita resmi. Adres sürüm taşıdığı için tarayıcı uzun süre saklar."""
    return Response(svg_gz, media_type="image/svg+xml", headers={
        "Content-Encoding": "gzip", "Cache-Control": f"{'private' if private else 'public'}, max-age=2592000"})


@router.get("/harita/{name}.svg", include_in_schema=False)
def map_picture(name: str):
    """Tanıtım sahneleri ve ülke haritası; hepsi önceden üretilmiş veriden."""
    place, night = name.removesuffix("-cizgi"), name.endswith("-cizgi")
    if place in samples.SCENES:
        return map_response(samples.picture(place, night))
    if place == "ulke":
        return map_response(turkey_map.country_picture("cizgi" if night else "gun"))
    raise HTTPException(404)


@router.get("/")
def landing(request: Request, yer: str = samples.DEFAULT, gece: int | None = None, db: Session = Depends(get_db),
            user: User | None = Depends(current_user)):
    plans = list(db.execute(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order)).scalars())
    scene = samples.scene(yer if yer in samples.SCENES else samples.DEFAULT, date.today())
    pick = gece if gece is not None and 0 <= gece < samples.NIGHTS else scene["pick"]
    return render(request, "public/landing.html", plans=plans, user=user, scene=scene, pick=pick, places=list(samples.SCENES.values()))


@router.get("/fiyatlar")
def pricing(request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    plans = list(db.execute(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order)).scalars())
    return render(request, "public/pricing.html", plans=plans, user=user)


@router.get("/yasal/{slug}")
def legal(slug: str, request: Request, user: User | None = Depends(current_user)):
    if slug not in texts.TITLES:
        raise HTTPException(404)
    return render(request, "public/legal.html", title=texts.TITLES[slug], user=user, parts=texts.parts(slug, settings.app_name, settings.support_email), draft=texts.DRAFT_NOTE if texts.DRAFT else None,
                  others=[(k, v) for k, v in texts.TITLES.items() if k != slug])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
