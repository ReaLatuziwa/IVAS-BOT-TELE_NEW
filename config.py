"""Konfigurasi bot via environment variables / file .env (tanpa dependency eksternal)."""
import os
from pathlib import Path


def load_env(path: str = ".env") -> None:
    """Parser .env sederhana (KEY=VALUE). Tidak menimpa env yang sudah ada."""
    p = Path(path)
    if not p.exists():
        return
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


class ConfigError(Exception):
    pass


class Config:
    """Semua pengaturan bot. Sumber: environment variables."""

    def __init__(self) -> None:
        self.ivas_api_key = os.environ.get("IVAS_API_KEY", "").strip()
        self.telegram_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        owner_raw = os.environ.get("OWNER_IDS", "").strip()
        self.owner_ids = {
            int(x) for x in owner_raw.replace(";", ",").split(",") if x.strip().isdigit()
        }
        # Target notifikasi OTP: chat id (negatif = grup). Kosong = chat pemilik.
        target_raw = os.environ.get("WATCH_TARGET_CHAT", "").strip()
        self.watch_target_chat = int(target_raw) if target_raw.lstrip("-").isdigit() else None
        # Watch otomatis jalan saat bot start? (on/off)
        self.watch_default = os.environ.get("WATCH_DEFAULT", "on").strip().lower() in ("1", "true", "on", "yes")
        # Interval polling pesan baru (detik). iVAS: maks 10 req/menit -> aman di >=60.
        try:
            self.poll_seconds = max(60, int(os.environ.get("POLL_SECONDS", "60")))
        except ValueError:
            self.poll_seconds = 60
        self.data_dir = Path(os.environ.get("DATA_DIR", "data"))
        self.api_timeout = int(os.environ.get("API_TIMEOUT", "20"))

    def validate(self) -> None:
        missing = []
        if not self.ivas_api_key:
            missing.append("IVAS_API_KEY (sk_live_... dari dashboard iVAS -> Developer API)")
        if not self.telegram_token:
            missing.append("TELEGRAM_BOT_TOKEN (dari @BotFather)")
        if not self.owner_ids:
            missing.append("OWNER_IDS (user ID Telegram kamu, cek @userinfobot)")
        if missing:
            raise ConfigError("Konfigurasi belum lengkap. Isi di file .env:\n  - " + "\n  - ".join(missing))