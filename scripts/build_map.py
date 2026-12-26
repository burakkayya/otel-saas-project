"""Türkiye haritası verisini OpenStreetMap ve açık yükselti karolarından üretir.

Kullanım:  python scripts/build_map.py <ham-klasör>      (numpy, Pillow ve scipy ister; uygulama bunlara bağlı değildir)
Çıktı: app/geo/turkiye.json.gz, relief.bin, relief.json, ulke.json (hazır ülke görünümü) ve ornek/ (tanıtım sahneleri;
yalnız bunlar için: python scripts/build_map.py --ornek). Atıf ve lisans: app/geo/README.md.

Ham klasör: Overpass çıktıları (T = area["ISO3166-1"="TR"][admin_level=2]->.t;) ve dem/{x}-{y}.png karoları
(https://s3.amazonaws.com/elevation-tiles-prod/terrarium/9/{x}/{y}.png, x 291-320, y 189-202)
  coast.json   way["natural"="coastline"](35.6,25.4,42.4,45.0);out skel geom;
  water.json   T (way(area.t)["natural"="water"](if:length()>6000);relation(area.t)["natural"="water"];);out geom;
  rivers.json  T way(area.t)["waterway"="river"];out skel geom;
  roads1.json  T way(area.t)["highway"~"^(motorway|trunk|primary)$"];out skel geom;
  roads2.json  T way(area.t)["highway"="secondary"];out skel geom;
  places.json  T node(area.t)["place"~"^(city|town|village|suburb)$"];out;
  border.json  relation["ISO3166-1"="TR"]["admin_level"="2"];out geom;
"""
from __future__ import annotations

import gzip
import json
import math
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services.turkey_map import COUNTRY, EAST, GEO, NORTH, RELIEF_K, SOUTH, WEST, _clip_line, _data, _relief, simplify, simplify_ring, window  # noqa: E402

SCALE = 10_000  # tam sayı koordinat: 0,0001 derece, yaklaşık 10 m
KX = math.cos(math.radians(39))
MX, MY = (WEST + EAST) / 2, (SOUTH + NORTH) / 2
HW, HH = (EAST - WEST) / 2, (NORTH - SOUTH) / 2
RELIEF_STEP = .005
Z, X0, X1, Y0, Y1 = 9, 291, 320, 189, 202  # yükselti karoları


def scaled(fn, pts, tol):
    """Boylamı enleme göre düzeltip sadeleştirir."""
    return [(x / KX, y) for x, y in fn([(x * KX, y) for x, y in pts], tol)]


def area_km2(pts) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1])) / 2 * KX * 111.2 ** 2


def chains(ways):
    """Uçları birleşen parçaları yönü koruyarak zincirler."""
    start = {w[0]: i for i, w in enumerate(ways)}
    ends = {w[-1] for w in ways}
    used, out = set(), []
    for i in [i for i, w in enumerate(ways) if w[0] not in ends] + list(range(len(ways))):
        if i in used:
            continue
        line = []
        while i is not None and i not in used:
            used.add(i)
            line += ways[i] if not line else ways[i][1:]
            i = start.get(line[-1])
        out.append(line)
    return out


def rings(ways):
    """Yönü karışık parçalardan kapalı halkalar kurar (ilişki üyeleri)."""
    left, out = [list(w) for w in ways if len(w) > 1], []
    while left:
        line = left.pop()
        while line[0] != line[-1]:
            for i, w in enumerate(left):
                if w[0] == line[-1]:
                    line += left.pop(i)[1:]
                elif w[-1] == line[-1]:
                    line += left.pop(i)[::-1][1:]
                else:
                    continue
                break
            else:
                break
        if line[0] == line[-1] and len(line) > 4:
            out.append(line[:-1])
    return out


def land_polygons(coast):
    """OSM'de kara çizginin solundadır: açık zincirler kutu kenarı boyunca saat yönünün tersine kapatılır."""
    closed, runs = [], []
    for line in coast:
        if line[0] == line[-1]:
            inside = all(WEST < x < EAST and SOUTH < y < NORTH for x, y in line)
            if inside:
                closed.append(line[:-1])
                continue
        for run in _clip_line([(x - MX, y - MY) for x, y in line], HW, HH):
            runs.append([(x + MX, y + MY) for x, y in run])
    runs = chains(runs)

    def along(p):  # güneybatıdan başlayıp doğu, kuzey, batı, güney sırasıyla çevre uzaklığı
        x, y = p
        d = {"s": abs(y - SOUTH), "e": abs(x - EAST), "n": abs(y - NORTH), "w": abs(x - WEST)}
        side = min(d, key=d.get)
        if d[side] > .002:
            return None
        a, b = EAST - WEST, NORTH - SOUTH
        return {"s": x - WEST, "e": a + y - SOUTH, "n": a + b + EAST - x, "w": 2 * a + b + NORTH - y}[side]

    total = 2 * (EAST - WEST + NORTH - SOUTH)
    corners = [(EAST - WEST, (EAST, SOUTH)), (EAST - WEST + NORTH - SOUTH, (EAST, NORTH)),
               (2 * (EAST - WEST) + NORTH - SOUTH, (WEST, NORTH)), (total, (WEST, SOUTH))]
    open_runs = []
    for r in runs:
        if r[0] == r[-1]:
            closed.append(r[:-1])
        elif along(r[0]) is None or along(r[-1]) is None:
            print("  uç kutu içinde kaldı, atlandı:", len(r), r[0], r[-1])
        else:
            open_runs.append(r)
    while open_runs:
        ring = open_runs.pop(0)
        while True:
            at = along(ring[-1])
            options = [((along(ring[0]) - at) % total, None)] + [((along(r[0]) - at) % total, r) for r in open_runs]
            gap, nxt = min(options, key=lambda o: o[0])
            for c, p in sorted(corners + [(c + total, p) for c, p in corners]):
                if at < c < at + gap:
                    ring.append(p)
            if nxt is None:
                break
            open_runs.remove(nxt)
            ring += nxt
        closed.append(ring)
    return closed


def pack(pts) -> list[int]:
    q = [(round(x * SCALE), round(y * SCALE)) for x, y in pts]
    q = [p for i, p in enumerate(q) if i == 0 or p != q[i - 1]]
    flat = list(q[0])
    for a, b in zip(q, q[1:]):
        flat += [b[0] - a[0], b[1] - a[1]]
    return flat


def geom(el):
    return [(p["lon"], p["lat"]) for p in el.get("geometry") or [] if p]


def lengths(pts):
    return sum(math.hypot((a[0] - b[0]) * KX, a[1] - b[1]) for a, b in zip(pts, pts[1:]))


def relief(raw: Path) -> None:
    import numpy as np
    from PIL import Image
    from scipy.ndimage import gaussian_filter, map_coordinates

    mosaic = np.zeros(((Y1 - Y0 + 1) * 256, (X1 - X0 + 1) * 256), dtype="float32")
    for x in range(X0, X1 + 1):
        for y in range(Y0, Y1 + 1):
            a = np.asarray(Image.open(raw / "dem" / f"{x}-{y}.png").convert("RGB"), dtype="float32")
            mosaic[(y - Y0) * 256:(y - Y0 + 1) * 256, (x - X0) * 256:(x - X0 + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    mosaic = gaussian_filter(np.clip(mosaic, 0, None), 1.4)
    cols, rows = round((EAST - WEST) / RELIEF_STEP) + 1, round((NORTH - SOUTH) / RELIEF_STEP) + 1
    lon = WEST + np.arange(cols) * RELIEF_STEP
    lat = np.radians(NORTH - np.arange(rows) * RELIEF_STEP)
    world = 256 * 2 ** Z
    px = (lon + 180) / 360 * world - X0 * 256 - .5
    py = (1 - np.log(np.tan(lat) + 1 / np.cos(lat)) / math.pi) / 2 * world - Y0 * 256 - .5
    yy, xx = np.meshgrid(py, px, indexing="ij")
    z = map_coordinates(mosaic, [yy, xx], order=1, mode="nearest")
    data = np.clip(np.sqrt(z) * RELIEF_K + .5, 0, 255).astype("uint8")
    (GEO / "relief.bin").write_bytes(zlib.compress(data.tobytes(), 9))
    (GEO / "relief.json").write_text(json.dumps({"cols": cols, "rows": rows, "step": RELIEF_STEP}), encoding="utf-8")
    print("kabartma", cols, "x", rows, "en yüksek", round(float(z.max())), "m,", (GEO / "relief.bin").stat().st_size // 1024, "KB")


def read(raw: Path, name: str) -> list[dict]:
    return json.loads((raw / f"{name}.json").read_text(encoding="utf-8"))["elements"]


def land_layer(raw: Path) -> list:
    land = [scaled(simplify_ring, p, .0003) for p in land_polygons(chains([geom(e) for e in read(raw, "coast")])) if abs(area_km2(p)) > .03]
    return [p for p in sorted(land, key=lambda p: -abs(area_km2(p))) if len(p) > 2]


def lake_layer(raw: Path) -> list:
    water = []
    for e in read(raw, "water"):
        water += rings([geom(e)]) if e["type"] == "way" else rings([geom(m) for m in e["members"] if m["type"] == "way" and m["role"] != "inner"])
    water = [scaled(simplify_ring, p, .0005) for p in water if abs(area_km2(p)) > .5]
    return [p for p in sorted(water, key=lambda p: -abs(area_km2(p))) if len(p) > 2]


def line_layer(raw: Path, name: str, tol: float, least: float) -> list:
    lines = chains([geom(e) for e in read(raw, name) if e.get("geometry")])
    return [scaled(simplify, c, tol) for c in lines if lengths(c) > least]


def border_layer(raw: Path) -> list:
    members = [m for e in read(raw, "border") for m in e["members"] if m["type"] == "way" and m["role"] == "outer"]
    return [scaled(simplify_ring, max(rings([geom(m) for m in members]), key=lambda p: abs(area_km2(p))), .001)]


def place_layer(raw: Path, land: list) -> list:
    """İl, ilçe ve semtlerin tamamı; köylerden nüfusu 700'ü geçenler, kıyıdakiler ve çevresinde başka yer adı olmayanlar."""
    rank, places, spare = {"city": 0, "town": 1, "suburb": 2, "village": 3}, [], []
    shore = {(round(x / .03), round(y / .03)) for p in land for x, y in p}
    for e in read(raw, "places"):
        tags = e["tags"]
        name, people = tags.get("name:tr") or tags.get("name"), tags.get("population", "")
        people = int(people) if people.isdigit() else 0
        x, y, r = e["lon"], e["lat"], rank[tags["place"]]
        if name and len(name) < 22:
            (places if r < 3 or people >= 700 or (round(x / .03), round(y / .03)) in shore else spare).append(
                [name, round(x * SCALE), round(y * SCALE), r, people])
    cell = lambda p: (p[1] // 400, p[2] // 400)  # noqa: E731  (0,04 derece, yaklaşık 4 km)
    filled = {cell(p) for p in places}
    for p in sorted(spare, key=lambda p: -p[4]):
        if cell(p) not in filled:
            filled.add(cell(p))
            places.append(p)
    return places


def main(raw: Path) -> None:
    GEO.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        jobs = {"land": pool.submit(land_layer, raw), "lakes": pool.submit(lake_layer, raw),
                "rivers": pool.submit(line_layer, raw, "rivers", .0007, .12), "road1": pool.submit(line_layer, raw, "roads1", .0006, .012),
                "road2": pool.submit(line_layer, raw, "roads2", .0008, .03), "border": pool.submit(border_layer, raw)}
        pool.submit(relief, raw).result()
        layers = {k: j.result() for k, j in jobs.items()}
    data = {"scale": SCALE, **{k: [pack(p) for p in v] for k, v in layers.items()}, "places": place_layer(raw, layers["land"])}
    out = GEO / "turkiye.json.gz"
    out.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0))
    for k, v in layers.items():
        print(f"{k:7} {len(v):6} parça {sum(len(p) for p in v):7} nokta")
    print("yer", len(data["places"]), "harita", out.stat().st_size // 1024, "KB")
    _data.cache_clear()
    _relief.cache_clear()
    country = window(*COUNTRY, detail=False, relief=6)
    (GEO / "ulke.json").write_text(json.dumps(country, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("ülke görünümü", (GEO / "ulke.json").stat().st_size // 1024, "KB")
    sample_scenes()


def sample_scenes() -> None:
    """Tanıtım sayfasındaki örnek yerlerin hazır resimleri (app/services/samples.py)."""
    from app.services.samples import SCENES, draw

    folder, names = GEO / "ornek", {}
    folder.mkdir(exist_ok=True)
    for slug, scene in SCENES.items():
        day, night, names[slug] = draw(scene)
        (folder / f"{slug}.svg.gz").write_bytes(day)
        (folder / f"{slug}-cizgi.svg.gz").write_bytes(night)
        print(f"örnek {slug:10} {len(day) // 1024} + {len(night) // 1024} KB")
    (folder / "yerler.json").write_text(json.dumps(names, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1] == "--ornek":
        sample_scenes()
    else:
        main(Path(sys.argv[1]))
