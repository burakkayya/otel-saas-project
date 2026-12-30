"""Uygulama testleri için demo sunucu: python mobile/test/sunucu.py (proje kökünden).

8020'de siteyi açar; 8021: /dur ve /basla bağlantı kopması, /bozuk sunucunun 503 vermesi, /dondur ve /coz yavaş yanıt.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path

env = {**os.environ, "DATABASE_URL": f"sqlite:///{(Path(tempfile.mkdtemp()) / 'app.db').as_posix()}", "DATA_PROVIDER": "demo", "SCHEDULER_ENABLED": "false",
       "SECRET_KEY": "uygulama-testi", "DATAFORSEO_LOGIN": "", "DATAFORSEO_PASSWORD": "", "SERPAPI_KEY": ""}
site: subprocess.Popen | None = None
proxy: HTTPServer | None = None


def start() -> None:
    global site
    if site is None:
        site = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8020"], env=env)
    for _ in range(120):
        try:
            urllib.request.urlopen("http://127.0.0.1:8020/health", timeout=2)
            return
        except OSError:
            time.sleep(0.5)
    raise SystemExit("Site açılmadı")


def stop() -> None:
    global site
    if site:
        site.terminate()
        site.wait()
        site = None


class Broken(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(503)
        self.end_headers()


def broken() -> None:
    """Önündeki sunucu ayakta, site kapalı: her adres 503."""
    global proxy
    stop()
    proxy = ThreadingHTTPServer(("127.0.0.1", 8020), Broken)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()


def fix() -> None:
    global proxy
    if proxy:
        proxy.shutdown()
        proxy.server_close()
        proxy = None
    start()


class Control(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        {"/dur": stop, "/basla": fix, "/bozuk": broken, "/dondur": lambda: site.send_signal(signal.SIGSTOP), "/coz": lambda: site.send_signal(signal.SIGCONT)}.get(self.path, lambda: None)()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"tamam")


if __name__ == "__main__":
    for step in (["init-db"], ["seed", "--scale", "0.5"]):
        subprocess.run([sys.executable, "-m", "app.cli", *step], env=env, check=True)
    start()
    print("HAZIR", flush=True)
    try:
        HTTPServer(("127.0.0.1", 8021), Control).serve_forever()
    finally:
        stop()
