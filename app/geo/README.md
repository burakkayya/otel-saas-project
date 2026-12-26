# Türkiye harita verisi

| Dosya | İçerik |
|---|---|
| `turkiye.json.gz` | Kıyı, göl, nehir, ana yollar, ülke sınırı ve yer adları (sadeleştirilmiş) |
| `relief.bin`, `relief.json` | 0,005° aralıklı yükselti ızgarası (kareköklü, zlib) |
| `ulke.json` | Hazır ülke görünümü |

- Kaynak: OpenStreetMap, 26 Aralık 2026 dökümü (Overpass API). © OpenStreetMap katkıcıları.
- Lisans: `turkiye.json.gz` ve `ulke.json` türev veritabanıdır, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) ile sunulur.
- Yükselti: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (Mapzen/Tilezen; Türkiye için SRTM, NASA/USGS, kamu malı; deniz tabanı kullanılmaz).
- Haritanın göründüğü her yerde "© OpenStreetMap katkıcıları" atfı bulunur (`ui.map_credit`).
- Yenilemek için: ham verileri `scripts/build_map.py` başındaki sorgularla indirip betiği ham klasörle çalıştırın.
