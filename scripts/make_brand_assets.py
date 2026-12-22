"""Marka varlıklarını üretir: logo dosyaları (docs/logo/svg), favicon ve deniz haritası eş derinlik çizgileri (tanıtım ve giriş zemini).

Kullanım:  python scripts/make_brand_assets.py
Çıktılar deterministiktir. docs/logo/png içindekiler bu SVG'lerden alınmıştır.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

IMG = Path(__file__).resolve().parents[1] / "app" / "static" / "img"

LOGO = Path(__file__).resolve().parents[1] / "docs" / "logo" / "svg"

INK, WHITE, CORAL, BLACK = "#0a1848", "#ffffff", "#ff6f4e", "#000000"

# Logo işareti "Kartlı kilit": otel odasının kapı kilidi; kart okuyucunun yerinde radar ekranı, altında kapı kolu.
# partials/ui.html içindeki brand_mark sade çizimin aynısıdır (python scripts/make_brand_assets.py --isaret yazdırır).


def _pt(cx: float, cy: float, r: float, deg: float) -> str:
    """Yukarıdan saat yönünde açı."""
    a = math.radians(deg)
    return f"{cx + r * math.sin(a):.2f} {cy - r * math.cos(a):.2f}"


def _circle(cx: float, cy: float, r: float) -> str:
    return f"M{cx - r:g} {cy:g}a{r:g} {r:g} 0 1 0 {2 * r:g} 0a{r:g} {r:g} 0 1 0 {-2 * r:g} 0z"


def _sector(cx: float, cy: float, r0: float, r1: float, a: float, b: float) -> str:
    return (f"M{_pt(cx, cy, r1, a)}A{r1:g} {r1:g} 0 0 1 {_pt(cx, cy, r1, b)}"
            f"L{_pt(cx, cy, r0, b)}A{r0:g} {r0:g} 0 0 0 {_pt(cx, cy, r0, a)}z")


def _lever(x: float, y: float, end: float, t: float, hub: float) -> str:
    """Kapı kolu: yuvarlak göbek ve ucu yuvarlak kol."""
    k = math.sqrt(hub * hub - t * t)
    return (f"M{x + k:.2f} {y - t:g}H{end - t:g}a{t:g} {t:g} 0 0 1 0 {2 * t:g}H{x + k:.2f}"
            f"A{hub:g} {hub:g} 0 1 1 {x + k:.2f} {y - t:g}z")


def _plate(x0: float, x1: float, rx: float, cx: float, cy: float, t: float, hub: float) -> str:
    """Kilit gövdesi; kolun çevresinde t ve hub kadar boşluk bırakır."""
    k = math.sqrt(hub * hub - t * t)
    low, top = cy + t, 97 - rx
    edge = x1 - rx + math.sqrt(rx * rx - max(0.0, low - top) ** 2)
    return (f"M{x0 + rx:g} 3H{x1 - rx:g}A{rx:g} {rx:g} 0 0 1 {x1:g} {3 + rx:g}V{cy - t:g}H{cx + k:.2f}"
            f"A{hub:g} {hub:g} 0 1 0 {cx + k:.2f} {low:g}H{edge:.2f}A{rx:g} {rx:g} 0 0 1 {x1 - rx:g} 97"
            f"H{x0 + rx:g}A{rx:g} {rx:g} 0 0 1 {x0:g} {97 - rx:g}V{3 + rx:g}A{rx:g} {rx:g} 0 0 1 {x0 + rx:g} 3z")


# Tam çizim: x 11–96, y 3–97
BODY = _plate(11, 71, 15, 41, 74, 10.75, 14) + _circle(41, 33, 21) + _circle(41, 33, 14.25) + _circle(41, 33, 10.75) + _circle(41, 33, 4.5)
SWEEP = _sector(41, 33, 14.25, 21, 8, 68) + _sector(41, 33, 4.5, 10.75, 8, 68)
SWEEP_MONO = _sector(41, 33, 15.9, 19.35, 8, 68)  # tek renkte tarama gövdeye değmez
LEVER = _lever(41, 74, 96.25, 6.25, 9.5)
# Sade çizim (40 piksel ve altı): tek halka, daha kalın kol
SMALL_BODY = _plate(7, 73, 16, 40, 75, 12.5, 16.5) + _circle(40, 32, 22) + _circle(40, 32, 8.5)
SMALL_SWEEP = _sector(40, 32, 8.5, 22, 0, 82)
SMALL_LEVER = _lever(40, 75, 97, 7.75, 11)
# Uygulama simgesi: kilit gövdesi karenin tam ortasında durur; kol sağa taşmasın diye biraz kısadır.
ICON_LEVER = _lever(41, 74, 87, 6.25, 9.5)
SMALL_ICON_LEVER = _lever(40, 75, 89, 7.75, 11)

# "OtelRadar" yazısı: Bricolage Grotesque 750, −0,045em aralık, çizgiye dönüştürülmüş. Taban y=0, büyük harf yüksekliği 40.
WORD_W = 273.6
WORD = "M18.92 0.84Q14.56 0.84 11.07 -0.51Q7.58 -1.86 5.1 -4.48Q2.61 -7.1 1.31 -10.94Q0 -14.78 0 -19.82Q0 -26.95 2.48 -31.59Q4.97 -36.22 9.35 -38.53Q13.72 -40.84 19.25 -40.84Q23.52 -40.84 27.01 -39.5Q30.49 -38.16 32.98 -35.54Q35.47 -32.92 36.83 -29.01Q38.18 -25.1 38.18 -20.03Q38.18 -14.82 36.79 -10.93Q35.39 -7.04 32.86 -4.42Q30.32 -1.8 26.78 -0.48Q23.23 0.84 18.92 0.84ZM19.19 -6.44Q22.28 -6.44 24.39 -7.97Q26.51 -9.5 27.62 -12.4Q28.72 -15.3 28.72 -19.48Q28.72 -23.88 27.58 -26.96Q26.44 -30.04 24.27 -31.63Q22.1 -33.23 18.97 -33.23Q15.96 -33.23 13.85 -31.69Q11.73 -30.16 10.6 -27.19Q9.46 -24.23 9.46 -19.92Q9.46 -16.69 10.12 -14.17Q10.78 -11.66 11.97 -9.95Q13.17 -8.24 15.02 -7.34Q16.87 -6.44 19.19 -6.44ZM54.53 0.77Q49.06 0.77 46.46 -2.15Q43.86 -5.08 43.86 -11.46V-24.66H39.3L39.47 -31.86H42.7Q44.58 -31.92 45.54 -32.46Q46.51 -33.01 46.74 -34.49L47.5 -39.01H52.75V-31.92H60.61V-24.38H52.75V-11.85Q52.75 -9.74 53.77 -8.76Q54.78 -7.78 56.84 -7.78Q58 -7.78 59.05 -8.03Q60.11 -8.28 60.84 -8.76V-0.17Q58.93 0.44 57.34 0.6Q55.74 0.77 54.53 0.77ZM78.87 0.84Q74.9 0.84 71.79 -0.23Q68.68 -1.3 66.51 -3.36Q64.33 -5.43 63.2 -8.45Q62.08 -11.46 62.08 -15.36Q62.08 -19.17 63.18 -22.36Q64.28 -25.56 66.34 -27.89Q68.4 -30.22 71.42 -31.49Q74.45 -32.76 78.22 -32.76Q82.01 -32.76 84.9 -31.54Q87.79 -30.32 89.68 -27.93Q91.57 -25.55 92.48 -22.09Q93.39 -18.64 93.11 -14.16L68.13 -13.98V-18.9L87.8 -19.09L84.55 -16.7Q84.96 -19.83 84.14 -21.82Q83.32 -23.8 81.76 -24.72Q80.19 -25.65 78.33 -25.65Q76.12 -25.65 74.46 -24.46Q72.79 -23.27 71.85 -21.02Q70.91 -18.77 70.91 -15.53Q70.91 -10.48 73.11 -8.15Q75.3 -5.82 78.82 -5.82Q80.5 -5.82 81.63 -6.28Q82.76 -6.73 83.5 -7.44Q84.23 -8.16 84.66 -9.04Q85.09 -9.91 85.34 -10.76L93.37 -9.03Q92.87 -6.79 91.81 -4.99Q90.74 -3.18 88.97 -1.86Q87.2 -0.54 84.72 0.15Q82.25 0.84 78.87 0.84ZM96.54 0V-43.49H105.61V0ZM111.15 0V-40H127.79Q131.09 -40 133.79 -39.49Q136.5 -38.97 138.57 -37.98Q140.65 -36.98 142.09 -35.56Q143.53 -34.14 144.26 -32.29Q144.98 -30.44 144.98 -28.2Q144.98 -26.08 144.32 -24.38Q143.65 -22.67 142.3 -21.39Q140.95 -20.12 138.91 -19.32Q136.86 -18.53 134.17 -18.17V-17.28Q137.47 -16.93 139.34 -15.78Q141.22 -14.64 142.27 -12.72Q143.31 -10.81 144.11 -8.07L146.45 0H136.2L134.4 -7.44Q133.85 -9.87 132.87 -11.22Q131.88 -12.58 130.37 -13.12Q128.85 -13.67 126.62 -13.67H120.38V0ZM120.38 -20.55H127.15Q131.06 -20.55 133.21 -22.06Q135.35 -23.58 135.35 -26.78Q135.35 -29.93 133.38 -31.44Q131.4 -32.95 127.37 -32.95H120.38ZM156.76 0.84Q154.11 0.84 152.05 -0.21Q149.99 -1.26 148.83 -3.29Q147.67 -5.31 147.67 -8.23Q147.67 -10.9 148.7 -12.68Q149.73 -14.45 151.72 -15.53Q153.71 -16.61 156.55 -17.32Q159.38 -18.04 163.06 -18.58Q164.87 -18.88 166.08 -19.16Q167.29 -19.43 167.9 -20.05Q168.52 -20.67 168.52 -21.85Q168.52 -23.46 167.37 -24.61Q166.22 -25.77 163.67 -25.77Q161.97 -25.77 160.55 -25.16Q159.13 -24.56 158.11 -23.37Q157.1 -22.18 156.62 -20.43L148.46 -22.87Q149.2 -25.37 150.59 -27.23Q151.98 -29.1 153.94 -30.34Q155.91 -31.59 158.46 -32.17Q161.01 -32.76 163.91 -32.76Q168.65 -32.76 171.65 -31.24Q174.66 -29.72 176.12 -26.54Q177.58 -23.36 177.58 -18.36V-13.2Q177.58 -11.06 177.67 -8.84Q177.76 -6.63 177.92 -4.42Q178.07 -2.2 178.31 0H170.14Q169.91 -1.46 169.68 -3.43Q169.45 -5.39 169.33 -7.44H168.23Q167.37 -5.15 165.78 -3.23Q164.18 -1.31 161.91 -0.24Q159.64 0.84 156.76 0.84ZM160.84 -5.76Q161.96 -5.76 163.11 -6.16Q164.26 -6.56 165.34 -7.29Q166.41 -8.02 167.3 -9.11Q168.2 -10.21 168.69 -11.53L168.58 -16.48L169.96 -16.18Q168.82 -15.42 167.4 -14.98Q165.98 -14.55 164.49 -14.3Q163.01 -14.06 161.57 -13.77Q160.13 -13.49 159 -13.04Q157.87 -12.59 157.22 -11.81Q156.57 -11.03 156.57 -9.67Q156.57 -7.88 157.76 -6.82Q158.96 -5.76 160.84 -5.76ZM194.05 0.84Q190.05 0.84 187.07 -1.2Q184.09 -3.24 182.42 -7.02Q180.75 -10.8 180.75 -16.01Q180.75 -20.84 182.21 -24.6Q183.66 -28.35 186.53 -30.5Q189.39 -32.65 193.61 -32.65Q196.68 -32.65 198.77 -31.52Q200.87 -30.39 202.25 -28.2Q203.63 -26.02 204.46 -22.77H205.91Q205.51 -24.8 205.16 -26.65Q204.81 -28.51 204.6 -30.15Q204.39 -31.78 204.39 -33.03V-43.49H213.68V-15.62V0H206.06L206 -9.33H204.7Q204.03 -5.81 202.62 -3.56Q201.2 -1.31 199.06 -0.24Q196.92 0.84 194.05 0.84ZM197.28 -6.66Q199.21 -6.66 200.57 -7.5Q201.92 -8.35 202.77 -9.67Q203.61 -11 204 -12.51Q204.39 -14.03 204.39 -15.36V-16.57Q204.39 -17.73 204.09 -18.93Q203.78 -20.12 203.19 -21.27Q202.6 -22.41 201.72 -23.31Q200.83 -24.22 199.66 -24.74Q198.5 -25.26 197.09 -25.26Q195 -25.26 193.52 -24.11Q192.04 -22.96 191.26 -20.88Q190.49 -18.8 190.49 -15.99Q190.49 -13.17 191.29 -11.07Q192.1 -8.97 193.66 -7.82Q195.21 -6.66 197.28 -6.66ZM226.22 0.84Q223.57 0.84 221.51 -0.21Q219.45 -1.26 218.29 -3.29Q217.13 -5.31 217.13 -8.23Q217.13 -10.9 218.16 -12.68Q219.19 -14.45 221.18 -15.53Q223.17 -16.61 226.01 -17.32Q228.84 -18.04 232.52 -18.58Q234.33 -18.88 235.54 -19.16Q236.75 -19.43 237.36 -20.05Q237.98 -20.67 237.98 -21.85Q237.98 -23.46 236.83 -24.61Q235.68 -25.77 233.13 -25.77Q231.42 -25.77 230.01 -25.16Q228.59 -24.56 227.57 -23.37Q226.56 -22.18 226.08 -20.43L217.92 -22.87Q218.66 -25.37 220.05 -27.23Q221.44 -29.1 223.4 -30.34Q225.37 -31.59 227.92 -32.17Q230.47 -32.76 233.36 -32.76Q238.11 -32.76 241.11 -31.24Q244.12 -29.72 245.58 -26.54Q247.04 -23.36 247.04 -18.36V-13.2Q247.04 -11.06 247.13 -8.84Q247.22 -6.63 247.38 -4.42Q247.53 -2.2 247.77 0H239.6Q239.36 -1.46 239.13 -3.43Q238.9 -5.39 238.79 -7.44H237.69Q236.83 -5.15 235.24 -3.23Q233.64 -1.31 231.37 -0.24Q229.1 0.84 226.22 0.84ZM230.3 -5.76Q231.41 -5.76 232.57 -6.16Q233.72 -6.56 234.8 -7.29Q235.87 -8.02 236.76 -9.11Q237.66 -10.21 238.15 -11.53L238.04 -16.48L239.41 -16.18Q238.28 -15.42 236.86 -14.98Q235.44 -14.55 233.95 -14.3Q232.47 -14.06 231.03 -13.77Q229.59 -13.49 228.46 -13.04Q227.33 -12.59 226.68 -11.81Q226.03 -11.03 226.03 -9.67Q226.03 -7.88 227.22 -6.82Q228.41 -5.76 230.3 -5.76ZM251.77 0V-15.11V-31.92H259.4L259.49 -21.06H260.68Q261.12 -25.22 262.3 -27.74Q263.48 -30.27 265.65 -31.46Q267.83 -32.65 271.04 -32.65Q271.55 -32.65 272.18 -32.61Q272.8 -32.58 273.62 -32.43L273.26 -22.58Q272.3 -23.05 271.21 -23.2Q270.11 -23.36 269.27 -23.36Q266.9 -23.36 265.17 -22.37Q263.45 -21.39 262.43 -19.42Q261.41 -17.45 261.05 -14.56V0Z"


def svg(w: float, h: float, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:g} {h:g}" width="{w * 4:g}" height="{h * 4:g}" role="img" '
            f'aria-label="OtelRadar"><title>OtelRadar</title>{body}</svg>\n')


def mark(ink: str, accent: str, small: bool = False, icon: bool = False) -> str:
    body, sweep, lever = (SMALL_BODY, SMALL_SWEEP, SMALL_LEVER) if small else (BODY, SWEEP, LEVER)
    if icon:
        lever = SMALL_ICON_LEVER if small else ICON_LEVER
    if ink == accent:
        sweep = SWEEP_MONO
    return f'<path fill-rule="evenodd" d="{body}" fill="{ink}"/><path d="{sweep}{lever}" fill="{accent}"/>'


def horizontal(ink: str, accent: str) -> str:
    """İşaret ile yazı ortadan hizalanır."""
    return svg(82 + WORD_W, 76, f'<g transform="translate(-2 4) scale(.68)">{mark(ink, accent)}</g>'
                                f'<path transform="translate(77 58)" d="{WORD}" fill="{ink}"/>')


def stacked(ink: str, accent: str) -> str:
    w = WORD_W + 24
    return svg(w, 222, f'<g transform="translate({w / 2 - 53.6 * 1.42:g} 4) scale(1.42)">{mark(ink, accent)}</g>'
                       f'<path transform="translate(12 204)" d="{WORD}" fill="{ink}"/>')


def app_icon(bg: str, ink: str, accent: str, rounded: bool = True, small: bool = False) -> str:
    k, cx = (0.82, 40) if small else (0.72, 41)  # cx: gövdenin ekseni
    r = ' rx="22"' if rounded else ""
    return svg(96, 96, f'<rect width="96" height="96"{r} fill="{bg}"/>'
                       f'<g transform="translate({48 - cx * k:.2f} {48 - 50 * k:g}) scale({k})">{mark(ink, accent, small, icon=True)}</g>')


def logo_files() -> dict[str, str]:
    out: dict[str, str] = {}
    for name, ink, accent in (("renkli", INK, CORAL), ("koyu-zemin", WHITE, CORAL), ("siyah", BLACK, BLACK), ("beyaz", WHITE, WHITE)):
        out[f"yatay-{name}"] = horizontal(ink, accent)
        out[f"dikey-{name}"] = stacked(ink, accent)
        out[f"isaret-{name}"] = svg(100, 100, f'<g transform="translate(-3.6 0)">{mark(ink, accent)}</g>')
    out["simge-lacivert"] = app_icon(INK, WHITE, CORAL)
    out["simge-mercan"] = app_icon(CORAL, INK, WHITE)
    out["simge-beyaz"] = app_icon(WHITE, INK, CORAL)
    out["simge-lacivert-kare"] = app_icon(INK, WHITE, CORAL, rounded=False)
    out["simge-kucuk"] = app_icon(INK, WHITE, CORAL, small=True)
    return out


def contours(w: int = 1600, h: int = 900, levels: int = 13) -> str:
    """Bir koyun eş derinlik çizgilerini andıran, iç içe düzensiz kapalı eğriler."""
    cx, cy = w * 0.68, h * 0.46
    paths = []
    for i in range(levels):
        base = 70 + i * 62
        pts = []
        for k in range(73):
            a = k / 72 * math.tau
            r = base * (1 + 0.16 * math.sin(3 * a + i * 0.35) + 0.09 * math.sin(5 * a - i * 0.6) + 0.05 * math.sin(9 * a + 1.3))
            pts.append((cx + r * 1.45 * math.cos(a), cy + r * math.sin(a)))
        d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"
        paths.append(f'<path d="{d}" opacity="{0.55 - i * 0.03:.2f}"/>')
    ticks = "".join(f'<path d="M{x} 0v{h}" opacity=".12"/>' for x in range(200, w, 200))
    ticks += "".join(f'<path d="M0 {y}h{w}" opacity=".12"/>' for y in range(150, h, 150))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" preserveAspectRatio="xMidYMid slice" '
            f'fill="none" stroke="#7fb6e6" stroke-width="1">{"".join(paths)}{ticks}</svg>\n')


if __name__ == "__main__":
    if "--isaret" in sys.argv:
        sys.exit(print(f"{SMALL_BODY}\n{SMALL_SWEEP}{SMALL_LEVER}"))
    LOGO.mkdir(parents=True, exist_ok=True)
    files = logo_files()
    for name, content in files.items():
        (LOGO / f"{name}.svg").write_text(content, encoding="utf-8", newline="\n")
    (IMG / "favicon.svg").write_text(files["simge-kucuk"], encoding="utf-8", newline="\n")
    (IMG / "chart-contours.svg").write_text(contours(), encoding="utf-8", newline="\n")
    print(f"{len(files)} logo dosyası, favicon.svg, chart-contours.svg yazıldı")
