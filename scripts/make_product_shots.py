"""Tanıtım sayfasındaki ürün görüntülerini çalışan uygulamadan üretir (demo veri, açık tema).

Kullanım (sunucu çalışırken):  python scripts/make_product_shots.py --base http://127.0.0.1:8020
Çıktı: app/static/img/shots/{panel,panel-telefon,rakipler,oneri,talep}.jpg ve her birinin piksel boyutu.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "app" / "static" / "img" / "shots"
# ad, adres, kırpılacak öğe, pencere eni, en fazla yükseklik, çözünürlük. Küçük basılan görüntüler dar pencerede çekilir: yazısı okunur kalır.
SHOTS = (
    ("panel", "/panel", ".app", 1280, 800, 1.75),
    ("panel-telefon", "/panel", ".app", 430, 720, 2),
    ("rakipler", "/panel/rakipler", ".comp-panel", 640, 520, 2),
    ("oneri", None, ".answer-row", 604, 520, 2),
    ("talep", "/panel/talep", ".content .panel", 640, 520, 2),
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8020")
    ap.add_argument("--user", default="otel9@otelradar.local", help="görüntüsü çekilecek demo otelin hesabı")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(locale="tr-TR")
        page = ctx.new_page()
        page.goto(a.base + "/giris")
        page.fill("input[name=email]", a.user)
        page.fill("input[name=password]", "Demo1234!")
        page.click("form button[type=submit]")
        page.wait_for_load_state("networkidle")
        state, detail = ctx.storage_state(), page.get_attribute("[data-f=link]", "href")
        for name, url, selector, width, height, scale in SHOTS:
            c = browser.new_context(viewport={"width": width, "height": 1000}, device_scale_factor=scale, color_scheme="light",
                                    locale="tr-TR", reduced_motion="reduce", storage_state=state)
            c.add_init_script("try{localStorage.setItem('or-theme','light')}catch(e){}")
            page = c.new_page()
            page.goto(a.base + (url or detail))
            # demo uyarısı ve telefonun sabit alt menüsü görüntüyü bölmesin; tanıtımda her görüntü "Örnek veri" etiketi taşır
            page.add_style_tag(content=".demo-banner{display:none!important}" + (".nav{display:none!important}" if width < 900 else ""))
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(500)
            box = page.locator(selector).first.bounding_box()
            clip = {**box, "height": min(box["height"], height)}
            if name == "oneri":  # çerçevesiz bölüm: yazı görüntünün kenarına yapışmasın
                clip.update(x=0, width=width)
            page.screenshot(path=str(OUT / f"{name}.jpg"), type="jpeg", quality=82, clip=clip, full_page=True)
            print(f"{name}.jpg {round(clip['width'] * scale)}x{round(clip['height'] * scale)}")
            c.close()
        browser.close()


if __name__ == "__main__":
    main()
