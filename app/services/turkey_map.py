"""Türkiye haritası: hazır veriden istenen pencereyi kırpar, sayfaya gömülecek SVG yollarını üretir.

Veri `app/geo/` altındadır (© OpenStreetMap katkıcıları, ODbL; yükselti Terrain Tiles) ve `scripts/build_map.py` ile üretilir.
Dış servise bağlanmaz: istek anında yalnızca bu dosyalar okunur, sonuç süreç içinde önbelleğe alınır.
Düzlem: orijin odak noktası, x doğuya, y güneye; birim CSS pikseli. `scale` bir enlem derecesinin kaç piksel olduğudur.
"""
from __future__ import annotations

import gzip
import json
import math
import zlib
from functools import lru_cache
from pathlib import Path

GEO = Path(__file__).resolve().parents[1] / "geo"
WEST, SOUTH, EAST, NORTH = 25.4, 35.6, 45.0, 42.4
KM_PER_DEG = 111.2
MIN_SCALE, MAX_SCALE = 700, 12_000
COUNTRY = (39.0, 35.2, 100.0, 1500, 670)  # ülke görünümü: enlem, boylam, ölçek, en, boy
Point = tuple[float, float]


def simplify(pts: list[Point], tol: float) -> list[Point]:
    """Douglas-Peucker sadeleştirmesi; `tol` noktalarla aynı birimdedir."""
    if len(pts) < 3:
        return pts
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        length, best, at = math.hypot(dx, dy), tol, None
        for i in range(a + 1, b):
            px, py = pts[i][0] - ax, pts[i][1] - ay
            d = abs(px * dy - py * dx) / length if length > 1e-12 else math.hypot(px, py)
            if d > best:
                best, at = d, i
        if at is not None:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [pts[i] for i in sorted(keep)]


def simplify_ring(ring: list[Point], tol: float) -> list[Point]:
    half = len(ring) // 2
    return simplify(ring[:half + 1], tol)[:-1] + simplify(ring[half:] + ring[:1], tol)[:-1]


@lru_cache(maxsize=1)
def _data() -> dict:
    raw = json.loads(gzip.decompress((GEO / "turkiye.json.gz").read_bytes()))
    k = raw["scale"]

    def boxed(flat: list[int]):
        x, y, pts = 0, 0, []
        for i in range(0, len(flat), 2):
            x, y = x + flat[i], y + flat[i + 1]
            pts.append((x / k, y / k))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys)), pts

    out = {key: [boxed(p) for p in raw[key]] for key in ("land", "lakes", "rivers", "road1", "road2", "border")}
    # önce il ve ilçe, sonra nüfusa göre belde ve köyler; "15 Temmuz", "… Mah." gibi mahalle adları haritada işe yaramaz
    out["places"] = sorted(((n, x / k, y / k, rank, pop) for n, x, y, rank, pop in raw["places"] if not (n.endswith("Mah.") or n[0].isdigit())),
                           key=lambda p: (min(p[3], 2), -p[4], -p[3]))
    return out


@lru_cache(maxsize=1)
def _relief() -> tuple[int, int, float, bytes]:
    """(sütun, satır, adım°, kareköklü yükselti baytları); ilk satır kuzeydedir."""
    meta = json.loads((GEO / "relief.json").read_text(encoding="utf-8"))
    return meta["cols"], meta["rows"], meta["step"], zlib.decompress((GEO / "relief.bin").read_bytes())


RELIEF_K = 3.5  # bayt = karekök(metre) × 3,5; alçak yerlerde 5 m, dağlarda 20 m hassasiyet


def _inside(shapes, lat: float, lng: float) -> bool:
    for (x0, y0, x1, y1), pts in shapes:
        if not (x0 <= lng <= x1 and y0 <= lat <= y1):
            continue
        inside, (px, py) = False, pts[-1]
        for x, y in pts:
            if (y > lat) != (py > lat) and lng < (px - x) * (lat - y) / (py - y) + x:
                inside = not inside
            px, py = x, y
        if inside:
            return True
    return False


def on_land(lat: float, lng: float) -> bool:
    """Nokta karada mı? Göller kara sayılmaz."""
    return _inside(_data()["land"], lat, lng) and not _inside(_data()["lakes"], lat, lng)


def covers(lat, lng) -> bool:
    """Konum Türkiye haritasının içinde mi? (Konumu olmayan ya da hatalı kayıtlar harita çizdirmez.)"""
    return lat is not None and lng is not None and SOUTH + .1 <= float(lat) <= NORTH - .1 and WEST + .1 <= float(lng) <= EAST - .1


def project(lat: float, lng: float, lat0: float, lng0: float, scale: float) -> Point:
    return (lng - lng0) * math.cos(math.radians(lat0)) * scale, (lat0 - lat) * scale


def fit_scale(points: list[Point], half_w: float, half_h: float) -> float:
    """(enlem farkı, boylam farkı) listesini yarı ölçüleri verilen çerçeveye sığdıran ölçek."""
    dy = max((abs(a) for a, _ in points), default=0)
    dx = max((abs(b) * .78 for _, b in points), default=0)
    raw = min(half_h / dy if dy else MAX_SCALE, half_w / dx if dx else MAX_SCALE)
    return float(round(max(MIN_SCALE, min(MAX_SCALE, raw)) / 100) * 100)


# --------------------------------------------------------------------------- kırpma ve yol yazımı
def _clip_ring(pts: list[Point], w: float, h: float) -> list[Point]:
    """Çokgeni ±w, ±h kutusuna kırpar (Sutherland-Hodgman)."""
    for axis, limit, sign in ((0, -w, 1), (0, w, -1), (1, -h, 1), (1, h, -1)):
        out: list[Point] = []
        for a, b in zip(pts[-1:] + pts[:-1], pts):
            ia, ib = (a[axis] - limit) * sign >= 0, (b[axis] - limit) * sign >= 0
            if ia != ib:
                t = (limit - a[axis]) / (b[axis] - a[axis])
                out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            if ib:
                out.append(b)
        pts = out
        if not pts:
            break
    return pts


def _clip_line(pts: list[Point], w: float, h: float) -> list[list[Point]]:
    """Çizgiyi ±w, ±h kutusuna kırpar (Liang-Barsky); kutudan çıkıp giren çizgi parçalara ayrılır."""
    runs: list[list[Point]] = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        t0, t1, dx, dy = 0.0, 1.0, bx - ax, by - ay
        for p, q in ((-dx, ax + w), (dx, w - ax), (-dy, ay + h), (dy, h - ay)):
            if p == 0:
                if q < 0:
                    t0, t1 = 1.0, 0.0
            elif p < 0:
                t0 = max(t0, q / p)
            else:
                t1 = min(t1, q / p)
        if t0 >= t1:
            continue
        a, b = (ax + dx * t0, ay + dy * t0), (ax + dx * t1, ay + dy * t1)
        if runs and t0 == 0 and runs[-1][-1] == a:
            runs[-1].append(b)
        else:
            runs.append([a, b])
    return runs


def _path(pts: list[Point], close: bool) -> str:
    """Göreli, tek ondalıklı SVG yolu."""
    x, y = round(pts[0][0], 1), round(pts[0][1], 1)
    out = [f"M{x:g} {y:g}"]
    for px, py in pts[1:]:
        dx, dy = round(px - x, 1), round(py - y, 1)
        if dx or dy:
            out.append(f"l{dx:g} {dy:g}")
            x, y = round(x + dx, 1), round(y + dy, 1)
    return "".join(out) + ("z" if close else "")


def _smooth(pts: list[Point]) -> str:
    """Kapalı eş yükselti eğrisi: köşeler denetim noktası, kenar ortaları eğri noktası."""
    mids = [(round((a[0] + b[0]) / 2), round((a[1] + b[1]) / 2)) for a, b in zip(pts, pts[1:] + pts[:1])]
    x, y = mids[-1]
    out = [f"M{x} {y}"]
    for (cx, cy), (mx, my) in zip(pts, mids):
        out.append(f"q{round(cx) - x} {round(cy) - y} {mx - x} {my - y}")
        x, y = mx, my
    return "".join(out) + "z"


# --------------------------------------------------------------------------- kabartma
def _loops(grid: list[list[float]], level: float) -> list[list[Point]]:
    """Izgarada `level` üstünde kalan alanların kapalı sınırları (marching squares); kenarı alçak kabul edilir."""
    rows, cols = len(grid), len(grid[0])
    seg: dict[tuple, tuple] = {}

    def cross(r0, c0, r1, c1):
        a, b = grid[r0][c0], grid[r1][c1]
        t = (level - a) / (b - a)
        return (c0 + (c1 - c0) * t, r0 + (r1 - r0) * t)

    pos: dict[tuple, Point] = {}
    for r in range(rows - 1):
        g0, g1 = grid[r], grid[r + 1]
        for c in range(cols - 1):
            a, b, d, e = g0[c] >= level, g0[c + 1] >= level, g1[c + 1] >= level, g1[c] >= level
            if a == b == d == e:
                continue
            top, right, bottom, left = ("h", r, c), ("v", r, c + 1), ("h", r + 1, c), ("v", r, c)
            corner = [(a, left, top), (b, top, right), (d, right, bottom), (e, bottom, left)]
            # yüksek taraf sağda kalacak biçimde: her "yüksek" köşe dizisi bir girişten bir çıkışa uzanır
            edges = [(a, b, top), (b, d, right), (d, e, bottom), (e, a, left)]
            ups = [k for x, y, k in edges if not x and y]
            downs = [k for x, y, k in edges if x and not y]
            if len(ups) == 1:
                seg[downs[0]] = ups[0]
            else:  # eyer: iki yüksek köşe ayrı ayrı kapatılır
                for hi, into, outof in corner:
                    if hi:
                        seg[outof] = into
            for k in ups + downs:
                if k not in pos:
                    kind, i, j = k
                    pos[k] = cross(i, j, i, j + 1) if kind == "h" else cross(i, j, i + 1, j)
    loops = []
    while seg:
        first = k = next(iter(seg))
        line = []
        while k in seg:
            line.append(pos[k])
            k = seg.pop(k)
        if k == first and len(line) > 3:
            loops.append(line)
    return loops


def _relief_paths(lat: float, lng: float, scale: float, w: float, h: float, steps: int) -> list[str]:
    cols, rows, step, raw = _relief()
    kx = math.cos(math.radians(lat))
    every = max(1, round(13 / (step * scale)))  # hücre ekranda en az ~13 px
    c0 = max(0, int((lng - w / kx / scale - WEST) / step) - every)
    c1 = min(cols - 1, int((lng + w / kx / scale - WEST) / step) + every)
    r0 = max(0, int((NORTH - lat - h / scale) / step) - every)
    r1 = min(rows - 1, int((NORTH - lat + h / scale) / step) + every)
    if c1 - c0 < 3 * every or r1 - r0 < 3 * every:
        return []
    rng = range(c0, c1 + 1, every)
    grid = [[(raw[r * cols + c] / RELIEF_K) ** 2 for c in rng] for r in range(r0, r1 + 1, every)]
    land = sorted(v for row in grid for v in row if v > 2)
    if len(land) < 20:
        return []
    low, high = land[int(len(land) * .12)], land[int(len(land) * .97)]
    if high - low < 25:  # düz ova: basamak uydurma
        return []
    pad = [-1.0] * (len(grid[0]) + 2)
    grid = [pad, *([-1.0, *row, -1.0] for row in grid), pad]
    out = []
    for i in range(1, steps + 1):
        level = low + (high - low) * i / (steps + .6)
        d = []
        for loop in _loops(grid, level + .01):
            pts = [project(NORTH - (r0 + (y - 1) * every) * step, WEST + (c0 + (x - 1) * every) * step, lat, lng, scale) for x, y in loop]
            pts = simplify_ring(pts, 1.6)
            if len(pts) > 3 and abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) > 700:
                d.append(_smooth(pts))
        out.append("".join(d))
    return out


# --------------------------------------------------------------------------- harita
@lru_cache(maxsize=256)
def places(lat: float, lng: float, scale: float, width: int, height: int) -> list[dict]:
    """Penceredeki yer adları, önemli olan önde; konumlar pencerenin ortasına göre."""
    out = []
    for name, x, y, rank, _pop in _data()["places"]:
        px, py = project(y, x, lat, lng, scale)
        if abs(px) < width / 2 and abs(py) < height / 2:
            out.append({"name": name, "x": round(px), "y": round(py), "rank": rank})
    return out


def window(lat: float, lng: float, scale: float, width: int, height: int, detail: bool = True, relief: int = 6) -> dict:
    """(lat, lng) ortada olacak biçimde width × height pikselik harita penceresi."""
    w, h = width / 2 + 60, height / 2 + 60  # pay: kesim kenarındaki kıyı çizgisi görünmesin
    kx = math.cos(math.radians(lat))
    box = (lng - w / kx / scale, lat - h / scale, lng + w / kx / scale, lat + h / scale)

    def near(b) -> bool:
        return b[0] < box[2] and b[2] > box[0] and b[1] < box[3] and b[3] > box[1]

    def flat(pts: list[Point]) -> list[Point]:
        return [((x - lng) * kx * scale, (lat - y) * scale) for x, y in pts]

    def fill(kind: str, tol: float = .6, smallest: float = 6) -> str:
        out = []
        for b, pts in _data()[kind]:
            if near(b) and max((b[2] - b[0]) * kx, b[3] - b[1]) * scale > smallest:
                ring = _clip_ring(flat(pts), w, h)
                ring = simplify_ring(ring, tol) if len(ring) > 3 else ring
                if len(ring) > 2:
                    out.append(_path(ring, True))
        return "".join(out)

    def lines(kind: str) -> str:
        out = []
        for b, pts in _data()[kind]:
            if near(b) and max((b[2] - b[0]) * kx, b[3] - b[1]) * scale > 14:
                out += [_path(simplify(run, .8), False) for run in _clip_line(flat(pts), w, h)]
        return "".join(out)

    labels = places(lat, lng, scale, width, height) if detail else []
    border = fill("border")
    return {"land": fill("land"), "lakes": fill("lakes"), "relief": _relief_paths(lat, lng, scale, w, h, relief) if relief else [],
            "border": "" if _whole_box(border, w, h) else border,
            "rivers": lines("rivers") if detail else "", "road1": lines("road1") if detail else "",
            "road2": lines("road2") if detail and scale >= 1200 else "", "labels": labels,
            "width": width, "height": height, "scale": scale, "id": f"{abs(hash((lat, lng, scale, width))) % 10**8:x}"}


@lru_cache(maxsize=1)
def country() -> dict:
    """Bütün Türkiye; ağır hesap olduğu için `scripts/build_map.py` hazır üretir."""
    return json.loads((GEO / "ulke.json").read_text(encoding="utf-8"))


def _whole_box(path: str, w: float, h: float) -> bool:
    """Sınır pencerenin tamamını kaplıyorsa çizmeye gerek yok."""
    return path.count("l") <= 4 and path.count("M") == 1 and f"{w:g}" in path and f"{h:g}" in path


def pick_labels(cmap: dict, taken: list[tuple[float, float, float, float]], limit: int = 8,
                frame: tuple[float, float, float, float] | None = None) -> list[dict]:
    """Fiyat etiketleriyle ve birbirleriyle çakışmayan yer adları (önce il, ilçe). Kutular (x0, y0, x1, y1)."""
    out: list[dict] = []
    boxes = list(taken)
    for n in cmap["labels"]:
        half = len(n["name"]) * 3.8 + 6
        b = (n["x"] - half, n["y"] - 14, n["x"] + half, n["y"] + 8)
        if frame and not (frame[0] < b[0] and b[2] < frame[2] and frame[1] < b[1] and b[3] < frame[3]):
            continue
        if any(b[0] < o[2] and b[2] > o[0] and b[1] < o[3] and b[3] > o[1] for o in boxes) or any(o["name"] == n["name"] for o in out):
            continue
        boxes.append((b[0] - 26, b[1] - 16, b[2] + 26, b[3] + 16))
        out.append(n)
        if len(out) == limit:
            break
    return out


# --------------------------------------------------------------------------- SVG
SEA, SEA_STEPS = "#0c1c53", (("#0f2360", 150), ("#132b72", 96), ("#183689", 54), ("#2147a8", 20))
LAND, RELIEF = "#d4c5a8", ("#d9ccb1", "#dfd3bb", "#e5dbc6", "#eae2d0", "#f0e9da", "#f6f1e6")
STYLES = ("gun", "cizgi")


def svg(m: dict, style: str = "gun", fit: str = "xMidYMid slice") -> str:
    """Harita penceresini tek başına duran bir SVG resmine çevirir. Yer adları resimde değil sayfadadır (yazı tipi için).

    `gun`: gündüz haritası (tanıtım, rakip haritası). `cizgi`: lacivert zemine oturan sakin çizim (sayfa başlıkları).
    """
    w, h = m["width"], m["height"]
    x, y = -w / 2, -h / 2
    head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{x:g} {y:g} {w} {h}" preserveAspectRatio="{fit}">'
    defs = f'<defs><path id="l" d="{m["land"]}"/><clipPath id="k"><use href="#l"/></clipPath></defs>'
    box = f'x="{x:g}" y="{y:g}" width="{w}" height="{h}"'
    abroad = f'<path d="M{x - 60:g} {y - 60:g}h{w + 120}v{h + 120}h{-w - 120}z{m["border"]}" fill-rule="evenodd" fill="{{}}" fill-opacity="{{}}"/>' if m["border"] else ""
    if style == "cizgi":
        coast = "".join(f'<use href="#l" fill="none" stroke="#6f93ee" stroke-opacity="{o}" stroke-width="{s}" stroke-linejoin="round"/>'
                        for o, s in ((.05, 90), (.06, 46), (.08, 16), (.75, 1.6)))
        relief = "".join(f'<path d="{p}" fill="#6f93ee" fill-opacity=".05" stroke="#8fb0ff" stroke-opacity=".34" stroke-width=".9"/>' for p in m["relief"])
        return (f'{head}{defs}{coast}<g clip-path="url(#k)"><rect {box} fill="#122666"/>{relief}{abroad.format("#0a1848", .6)}</g>'
                f'<path d="{m["lakes"]}" fill="#0a1848" stroke="#6f93ee" stroke-opacity=".6"/>'
                f'<path d="{m["road1"]}" fill="none" stroke="#c9d8ff" stroke-opacity=".3" stroke-width="1.4"/></svg>')
    coast = "".join(f'<use href="#l" fill="none" stroke="{c}" stroke-width="{s}" stroke-linejoin="round"/>' for c, s in SEA_STEPS)
    relief = "".join(f'<path d="{p}" fill="{c}" stroke="#b9a884" stroke-opacity=".5" stroke-width=".8"/>' for c, p in zip(RELIEF, m["relief"]))
    return (f'{head}{defs}<rect {box} fill="{SEA}"/>{coast}<g clip-path="url(#k)"><rect {box} fill="{LAND}"/>{relief}{abroad.format("#9aa3b8", .72)}</g>'
            f'<path d="{m["rivers"]}" fill="none" stroke="#5f86cf" stroke-width="1.6"/><path d="{m["lakes"]}" fill="#2147a8"/>'
            f'<path d="{m["road2"]}" fill="none" stroke="#fff" stroke-opacity=".6" stroke-width="1.4"/><path d="{m["road1"]}" fill="none" stroke="#fff" stroke-width="2.6"/></svg>')


@lru_cache(maxsize=128)
def picture(lat: float, lng: float, scale: float, width: int, height: int, style: str = "gun") -> bytes:
    """Sayfaya <img> olarak giden, sıkıştırılmış harita resmi."""
    return gzip.compress(svg(window(lat, lng, scale, width, height), style).encode(), 6)


@lru_cache(maxsize=2)
def country_picture(style: str = "gun") -> bytes:
    return gzip.compress(svg(country(), style).encode(), 6)


def warm() -> None:
    """Harita verisini belleğe alır (~1,5 sn); açılışta arka planda çağrılır ki ilk ziyaretçi beklemesin."""
    _data()
    _relief()
