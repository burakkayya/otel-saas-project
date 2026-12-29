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
    # Boşsa demo modunda demo illeri, canlı modda HOTEL_CITIES illeri (o da boşsa Muğla ve Antalya) taranır.
    scan_provinces_raw: str = field(default_factory=lambda: os.getenv("SCAN_PROVINCES", ""))

    # Tarama ufku (kaç gün ileriye fiyat çekilecek)
    horizon_days: int = field(default_factory=lambda: int(os.getenv("HORIZON_DAYS", "60")))
    trial_days: int = 60   # yeni otelin ücretsiz deneme süresi
    pilot_months: int = 6  # pilot otele yönetim ekranından verilen ücretsiz süre
    compset_size: int = 8  # otomatik kurulan rakip seti; paketin rakip sınırı daha küçükse o geçerli

    # Ücretsiz fiyat raporu: günde en çok kaç yeni rapor (canlıda rapor başına en çok 11 istek, yaklaşık 0,08 €)
    report_daily_limit: int = field(default_factory=lambda: int(os.getenv("REPORT_DAILY_LIMIT", "20")))

    # Harici API anahtarları
    # DataForSEO: Google Hotels (rakip fiyatı) ve Google Trends (arama ilgisi)
    dataforseo_login: str = field(default_factory=lambda: os.getenv("DATAFORSEO_LOGIN", ""))
    dataforseo_password: str = field(default_factory=lambda: os.getenv("DATAFORSEO_PASSWORD", ""))
    # İl -> taranacak ilçe/şehir adları ("Muğla:Bodrum,Marmaris;Antalya:Kemer"); boşsa varsayılan liste
    hotel_cities: str = field(default_factory=lambda: os.getenv("HOTEL_CITIES", ""))
    hotel_max_per_city: int = field(default_factory=lambda: int(os.getenv("HOTEL_MAX_PER_CITY", "40")))
    # SerpApi (Google Flights, Google Hotels); ücretsiz plan ayda 250 istek
    serpapi_key: str = field(default_factory=lambda: os.getenv("SERPAPI_KEY", ""))
    serpapi_monthly_limit: int = field(default_factory=lambda: int(os.getenv("SERPAPI_MONTHLY_LIMIT", "240")))
    # PredictHQ (etkinlikler) şimdilik kapalı: abonelik bitti. Açmak için PREDICTHQ_ENABLED=true ve geçerli anahtar
    predicthq_enabled: bool = field(default_factory=lambda: _bool("PREDICTHQ_ENABLED", False))
    predicthq_token: str = field(default_factory=lambda: os.getenv("PREDICTHQ_TOKEN", ""))
    google_maps_key: str = field(default_factory=lambda: os.getenv("GOOGLE_MAPS_KEY", ""))
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "claude-haiku-5-5"))

    # E-posta (herhangi bir SMTP hesabı; boşsa e-posta gönderilmez)
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: int(os.getenv("SMTP_PORT", "587")))
    smtp_user: str = field(default_factory=lambda: os.getenv("SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", ""))
    smtp_from: str = field(default_factory=lambda: os.getenv("SMTP_FROM", ""))
    # E-postalardaki bağlantıların kökü (istek başlığına güvenilmez)
    public_url: str = field(default_factory=lambda: os.getenv("PUBLIC_URL", "http://localhost:8000"))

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
        keys = {
            "DataForSEO (Google Hotels, Trends)": bool(self.dataforseo_login and self.dataforseo_password),
            "SerpApi (uçuş fiyatı, kahvaltı ve oda bilgisi)": bool(self.serpapi_key),
            "Google Places": bool(self.google_maps_key),
            "LLM (oda eşleme)": bool(self.llm_api_key),
            "E-posta (SMTP)": bool(self.smtp_host and self.smtp_from),
        }
        if self.predicthq_enabled:
            keys["PredictHQ (etkinlikler)"] = bool(self.predicthq_token)
        return keys


settings = Settings()
