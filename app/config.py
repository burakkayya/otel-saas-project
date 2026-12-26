"""Uygulama ayarları. Tüm değerler ortam değişkenlerinden (.env) okunur."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Basit .env okuyucu (ek bağımlılık gerektirmez). Var olan ortam değişkenlerini ezmez."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "evet"}


@dataclass
class Settings:
    app_name: str = field(default_factory=lambda: os.getenv("APP_NAME", "OtelRadar"))
    timezone: str = field(default_factory=lambda: os.getenv("APP_TZ", "Europe/Istanbul"))
    environment: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    secret_key: str = field(default_factory=lambda: os.getenv("SECRET_KEY", "dev-secret-change-me"))
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'data' / 'app.db').as_posix()}"
        )
    )
    # 'demo' = sentetik veri üreticisi, 'live' = gerçek API istemcileri
    data_provider: str = field(default_factory=lambda: os.getenv("DATA_PROVIDER", "demo"))
    password_iterations: int = field(default_factory=lambda: int(os.getenv("PASSWORD_ITERATIONS", "200000")))
    session_max_age: int = 60 * 60 * 12
    scheduler_enabled: bool = field(default_factory=lambda: _bool("SCHEDULER_ENABLED", False))
    secure_cookies: bool = field(default_factory=lambda: _bool("SECURE_COOKIES", False))

    # Abonesi olmasa da taranan iller; abonesi olan iller kendiliğinden eklenir (bkz. services/regions.py).
    # Boşsa demo modunda demo illeri, canlı modda LITEAPI_CITIES illeri (o da boşsa Muğla ve Antalya) taranır.
    scan_provinces_raw: str = field(default_factory=lambda: os.getenv("SCAN_PROVINCES", ""))

    # Tarama ufku (kaç gün ileriye fiyat çekilecek)
    horizon_days: int = field(default_factory=lambda: int(os.getenv("HORIZON_DAYS", "60")))
    compset_size: int = 5

    # Harici API anahtarları
    # LiteAPI (Nuitee): rakip fiyatı ve kalan oda
    liteapi_key: str = field(default_factory=lambda: os.getenv("LITEAPI_KEY", ""))
    # İl -> taranacak ilçe/şehir adları ("Muğla:Bodrum,Marmaris;Antalya:Kemer"); boşsa varsayılan liste
    liteapi_cities: str = field(default_factory=lambda: os.getenv("LITEAPI_CITIES", ""))
    liteapi_max_hotels_per_city: int = field(default_factory=lambda: int(os.getenv("LITEAPI_MAX_HOTELS_PER_CITY", "40")))
    # Kalan oda merdiveni ("2,3,5,8"); boş bırakılırsa kalan oda sorgulanmaz
    liteapi_room_ladder: str = field(default_factory=lambda: os.getenv("LITEAPI_ROOM_LADDER", "2,3,5,8"))
    # Boş değilse yalnızca bu LiteAPI otel kimlikleri taranır (virgülle)
    liteapi_hotel_ids: str = field(default_factory=lambda: os.getenv("LITEAPI_HOTEL_IDS", ""))
    dataforseo_login: str = field(default_factory=lambda: os.getenv("DATAFORSEO_LOGIN", ""))
    dataforseo_password: str = field(default_factory=lambda: os.getenv("DATAFORSEO_PASSWORD", ""))
    # Uçuş talebi vekili (Aviasales fiyat önbelleği)
    travelpayouts_token: str = field(default_factory=lambda: os.getenv("TRAVELPAYOUTS_TOKEN", ""))
    # SerpApi (Google Hotels): şimdilik yalnızca doğrulama yoklamalarında kullanılıyor
    serpapi_key: str = field(default_factory=lambda: os.getenv("SERPAPI_KEY", ""))
    predicthq_token: str = field(default_factory=lambda: os.getenv("PREDICTHQ_TOKEN", ""))
    google_maps_key: str = field(default_factory=lambda: os.getenv("GOOGLE_MAPS_KEY", ""))
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "claude-haiku-5-5"))

    # İlk kurulum yöneticisi
    admin_email: str = field(default_factory=lambda: os.getenv("ADMIN_EMAIL", "admin@otelradar.local"))
    admin_password: str = field(default_factory=lambda: os.getenv("ADMIN_PASSWORD", "Admin123!"))

    @property
    def is_demo(self) -> bool:
        return self.data_provider != "live"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def configured_keys(self) -> dict[str, bool]:
        return {
            "LiteAPI (rakip fiyatı)": bool(self.liteapi_key),
            "DataForSEO (Google Hotels)": bool(self.dataforseo_login and self.dataforseo_password),
            "Travelpayouts (uçuş)": bool(self.travelpayouts_token),
            "PredictHQ": bool(self.predicthq_token),
            "Google Places": bool(self.google_maps_key),
            "LLM (oda eşleme)": bool(self.llm_api_key),
        }


settings = Settings()
