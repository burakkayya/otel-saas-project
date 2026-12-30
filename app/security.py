"""Parola özetleme, CSRF ve basit giriş denemesi sınırlaması."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

from app.config import settings

_ALGO = "pbkdf2_sha256"


def hash_password(password: str, iterations: int | None = None) -> str:
    iterations = iterations or settings.password_iterations
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{_ALGO}${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt_b64, hash_b64 = stored.split("$")
        if algo != _ALGO:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iters))
        return hmac.compare_digest(dk, expected)
    except (ValueError, TypeError):
        return False


def password_problems(password: str) -> list[str]:
    problems = []
    if len(password) < 8:
        problems.append("Parola en az 8 karakter olmalı.")
    if not any(c.isdigit() for c in password):
        problems.append("Parola en az bir rakam içermeli.")
    if not any(c.isalpha() for c in password):
        problems.append("Parola en az bir harf içermeli.")
    return problems


# ------------------------------------------------------------- Parola sıfırlama
RESET_TTL = 3600


def _reset_sig(user_id: int, expires: int, password_hash: str) -> str:
    msg = f"reset:{user_id}:{expires}:{password_hash}".encode()
    return hmac.new(settings.secret_key.encode(), msg, hashlib.sha256).hexdigest()


def password_stamp(password_hash: str) -> str:
    """Oturumda tutulan iz: parola değişince eski oturumlar geçersizleşir."""
    return hmac.new(settings.secret_key.encode(), f"oturum:{password_hash}".encode(), hashlib.sha256).hexdigest()[:20]


def make_reset_token(user_id: int, password_hash: str, now: float | None = None) -> str:
    expires = int((now or time.time()) + RESET_TTL)
    return f"{user_id}.{expires}.{_reset_sig(user_id, expires, password_hash)}"


def read_reset_token(token: str, hash_of, now: float | None = None) -> int | None:
    """Geçerliyse kullanıcı kimliği. İmza mevcut parola özetini içerdiği için bağlantı tek kullanımlıktır."""
    try:
        uid, expires, sig = token.split(".")
        uid, expires = int(uid), int(expires)
    except ValueError:
        return None
    stored = hash_of(uid)
    if not stored or expires < (now or time.time()):
        return None
    return uid if hmac.compare_digest(sig, _reset_sig(uid, expires, stored)) else None


# ----------------------------------------------------------------------------- CSRF
def get_csrf_token(session: dict) -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def csrf_valid(session: dict, submitted: str | None) -> bool:
    expected = session.get("csrf_token")
    return bool(expected and submitted and hmac.compare_digest(expected, submitted))


# ------------------------------------------------------------- Giriş denemesi limiti
class LoginRateLimiter:
    """Aynı IP + e-posta için pencere içinde en fazla N başarısız deneme."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 300):
        self.max_attempts = max_attempts
        self.window = window_seconds
        self._fails: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str) -> deque[float]:
        q = self._fails[key]
        now = time.monotonic()
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def is_blocked(self, key: str) -> bool:
        return len(self._prune(key)) >= self.max_attempts

    def register_failure(self, key: str) -> None:
        self._prune(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._fails.pop(key, None)


login_limiter = LoginRateLimiter()
reset_limiter = LoginRateLimiter(max_attempts=3, window_seconds=900)
report_limiter = LoginRateLimiter(max_attempts=10, window_seconds=3600)  # ücretsiz rapor: adres başına saatte 10 arama
