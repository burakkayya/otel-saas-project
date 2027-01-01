"""E-posta gönderimi (standart SMTP). Ayar yoksa gönderilmez; hata akışı bozmaz."""
from __future__ import annotations

import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.config import settings

log = logging.getLogger(__name__)


def configured() -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


def send(to: str, subject: str, body: str) -> bool:
    if not configured():
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
    msg.set_content(body)
    try:
        ctx = ssl.create_default_context()
        if settings.smtp_port == 465:
            server = smtplib.SMTP_SSL(settings.smtp_host, 465, timeout=15, context=ctx)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        with server:
            if settings.smtp_port != 465:
                server.starttls(context=ctx)
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException) as exc:
        # Hata metninde alıcının adresi olabilir: yalnız türü ve kodu yazılır
        codes = [c for c, _ in getattr(exc, "recipients", {}).values()] or [getattr(exc, "smtp_code", "")]
        log.error("E-posta gönderilemedi: %s %s", type(exc).__name__, *codes[:1])
        return False


def after_commit(db: Session, messages: list[tuple[str, str, str]]) -> None:
    """Kayıt kesinleşince arka planda gönderir: istek SMTP'yi beklemez, geri alınan işlem için e-posta çıkmaz."""
    db.info.setdefault("mail", []).extend(messages)


@event.listens_for(Session, "after_commit")
def _send_waiting(db: Session) -> None:
    waiting = db.info.pop("mail", None)
    if waiting:
        threading.Thread(target=lambda: [send(*m) for m in waiting]).start()  # süreç kapanırken gönderimin bitmesi beklenir


@event.listens_for(Session, "after_rollback")
def _forget_waiting(db: Session) -> None:
    db.info.pop("mail", None)
