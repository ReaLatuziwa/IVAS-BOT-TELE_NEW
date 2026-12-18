"""Bot Telegram pribadi untuk akun iVAS (ivasms.com) — pakai Developer API resmi.

Fitur:
  /start, /help, /menu      — bantuan
  /status                   — cek koneksi API, rate limit, konfigurasi
  /numbers [hal] [cari]     — daftar nomor di akun kamu (paging + filter range)
  /num <nomor>              — detail semua SMS yang diterima sebuah nomor
  /sms [n]                  — SMS masuk terbaru (default 10, max 30)
  /smsd <YYYY-MM-DD>        — SMS pada tanggal tertentu
  /otp                      — OTP terbaru hari ini (hanya pesan berkode)
  /stats [7d|30d|92d] [day|week|month] — statistik + earning + breakdown
  /top                      — top nomor berdasarkan pesan
  /watch on|off             — aktif/nonaktif notifikasi SMS baru
  /watch target             — arahkan notifikasi ke chat/grup ini
  /watch filter <keyword>   — hanya forward SMS yang source/pesannya cocok
  /watch filters            — lihat daftar filter
  /watch unfilter <keyword> / /watch clearfilters
  /watch number <nomor>      — hanya pantau nomor tertentu
  /watch numbers            — daftar nomor yang dipantau
  /watch unnumber <nomor> / /watch clearnumbers

Keamanan:
  - Hanya OWNER_IDS (kamu) yang boleh memakai bot.
  - API key & token hanya di .env (jangan pernah di-commit ke git!).

Catatan rate limit iVAS (resmi): 10 req/menit per akun. Client kami sudah
throttle otomatis (maks 9/menit) dan menghormati Retry-After saat 429.
"""
import hashlib
import logging
import re
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import requests

from config import Config, ConfigError, load_env
from formatters import (
    esc,
    fmt_breakdown,
    fmt_message_sms,
    fmt_numbers_page,
    fmt_sms_list,
    fmt_statistics,
)
from ivas_api import IvasApiError, IvasClient
from otp_parser import looks_like_otp, pick_code
from store import Store

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("ivas.bot")

TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# --------------------------------------------------------------------------- tg
class Telegram:
    """Wrapper minimal Telegram Bot API (long polling + sendMessage)."""

    def __init__(self, token: str, timeout: int = 25):
        self.token = token
        self.timeout = timeout
        self.session = requests.Session()
        self.offset = 0

    def call(self, method: str, payload: Optional[Dict[str, Any]] = None) -> Any:
        url = TELEGRAM_API.format(token=self.token, method=method)
        for attempt in (1, 2, 3):
            try:
                resp = self.session.post(url, json=payload or {}, timeout=self.timeout)
                body = resp.json()
                if body.get("ok"):
                    return body.get("result")
                desc = body.get("description", "unknown")
                # 429 dari Telegram: tunggu retry_after
                if resp.status_code == 429:
                    params = body.get("parameters") or {}
                    wait = int(params.get("retry_after", 3)) + 1
                    log.warning("Telegram 429, tunggu %ss", wait)
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"Telegram error: {desc}")
            except requests.RequestException as exc:
                if attempt == 3:
                    raise
                log.warning("Jaringan Telegram gagal (%s), retry...", exc)
                time.sleep(2 * attempt)
        raise RuntimeError("Telegram: gagal setelah 3 percobaan.")

    def get_updates(self) -> List[Dict[str, Any]]:
        return self.call("getUpdates", {"offset": self.offset, "timeout": 30}) or []

    def send(self, chat_id: int, text: str, reply_to: Optional[int] = None) -> None:
        payload: Dict[str, Any] = {
            "chat_id": chat_id,
            "text": text[:4000],
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_to:
            payload["reply_to_message_id"] = reply_to
        self.call("sendMessage", payload)

    def ack_update(self, update: Dict[str, Any]) -> None:
        self.offset = update["update_id"] + 1


# ------------------------------------------------------------------------- bot
class IvasBot:
    def __init__(self) -> None:
        load_env()
        self.config = Config()
        self.config.validate()
        self.api = IvasClient(self.config.ivas_api_key, timeout=self.config.api_timeout)
        self.tg = Telegram(self.config.telegram_token)
        self.store = Store(self.config.data_dir)
        self.username: Optional[str] = None

    # ---------------------------------------------------------------- helpers
    def fingerprint(self, m: Dict[str, Any]) -> str:
        raw = f"{m.get('received_at')}|{m.get('number')}|{m.get('source')}|{m.get('message')}"
        return hashlib.md5(raw.encode("utf-8", "replace")).hexdigest()

    def is_owner(self, update: Dict[str, Any]) -> bool:
        msg = update.get("message") or update.get("edited_message") or {}
        return msg.get("from", {}).get("id") in self.config.owner_ids

    def chat_id(self, update: Dict[str, Any]) -> int:
        msg = update.get("message") or update.get("edited_message") or {}
        return msg.get("chat", {}).get("id", 0)

    def message_text(self, update: Dict[str, Any]) -> str:
        msg = update.get("message") or update.get("edited_message") or {}
        return (msg.get("text") or "").strip()

    def reply(self, update: Dict[str, Any], text: str) -> None:
        msg = update.get("message") or update.get("edited_message") or {}
        self.tg.send(self.chat_id(update), text, reply_to=msg.get("message_id"))

    def err_text(self, exc: Exception) -> str:
        if isinstance(exc, IvasApiError):
            if exc.status == 401:
                return "❌ API key iVAS ditolak (UNAUTHORIZED). Cek ulang Developer API key kamu."
            if exc.status == 403:
                return "❌ API belum diaktifkan untuk akunmu (API_DISABLED) atau akses ditolak."
            if exc.status == 429:
                return f"⏳ Rate limit iVAS tercapai. Coba lagi {exc.retry_after or 60}s."
            if exc.status == 0:
                return f"❌ Gagal terhubung ke iVAS: {exc.message}"
            return f"❌ iVAS error [{exc.status}] {exc.code}: {esc(exc.message)}"
        return f"❌ Terjadi kesalahan: {esc(str(exc))}"

    # ---------------------------------------------------------------- commands
    def handle(self, update: Dict[str, Any]) -> None:
        if not self.is_owner(update):
            # Bot ini privat: abaikan semua non-owner secara diam-diam.
            return
        text = self.message_text(update)
        if not text:
            return
        try:
            cmd, _, args = text.partition(" ")
            cmd = cmd.split("@")[0].lower()
            args = args.strip()
            handler = getattr(self, f"cmd_{cmd.lstrip('/')}", None) or getattr(self, f"cmd_{cmd.lstrip('/').split('_')[0]}", None)
            if cmd in ("/start", "/menu"):
                self.cmd_help(update)
            elif hasattr(self, f"cmd_{cmd.lstrip('/')}"):
                getattr(self, f"cmd_{cmd.lstrip('/')}")(update, args)
            elif handler:
                handler(update, args)
            else:
                self.reply(update, f"❓ Perintah tidak dikenal: {esc(cmd)}. Ketik /help.")
        except IvasApiError as exc:
            self.reply(update, self.err_text(exc))
        except Exception as exc:  # pragma: no cover
            log.error("Handler error: %s\n%s", exc, traceback.format_exc())
            self.reply(update, f"❌ Kesalahan internal: {esc(str(exc))}")

    def cmd_help(self, update: Dict[str, Any], args: str = "") -> None:
        self.reply(update, (
            "🤖 <b>Bot iVAS Pribadi</b> — akses resmi via Developer API\n\n"
            "<b>Monitoring</b>\n"
            "/status — cek koneksi API & rate limit\n"
            "/sms [n] — SMS masuk terbaru (default 10)\n"
            "/smsd YYYY-MM-DD — SMS pada tanggal itu\n"
            "/otp — OTP terbaru hari ini (dengan kode)\n"
            "/num &lt;nomor&gt; — semua SMS satu nomor\n\n"
            "<b>Nomor & Statistik</b>\n"
            "/numbers [halaman] [kata range] — daftar nomor\n"
            "/stats [7d|30d|92d] [day|week|month]\n"
            "/top — top nomor berdasarkan pesan\n\n"
            "<b>Notifikasi OTP ke grup</b>\n"
            "/watch on · /watch off — nyalakan/matikan watcher\n"
            "/watch target — kirim notifikasi ke chat ini (lakukan di grup!)\n"
            "/watch filter &lt;keyword&gt; — filter source/pesan\n"
            "/watch filters — daftar filter aktif\n"
            "/watch unfilter &lt;keyword&gt; — hapus filter\n"
            "/watch number &lt;nomor&gt; — pantau hanya nomor ini\n"
            "/watch numbers — daftar nomor dipantau\n"
            "/watch clearfilters · /watch clearnumbers\n\n"
            "⚠️ Bot ini hanya untuk kamu (OWNER). Rate limit API dijaga otomatis."
        ))

    def cmd_status(self, update: Dict[str, Any], args: str = "") -> None:
        try:
            body = self.api.messages(per_page=1)
            total = body.get("pagination", {}).get("total", "?")
        except IvasApiError as exc:
            total = None
            err = exc
        else:
            err = None
        lines = [
            "🩺 <b>Status bot</b>",
            f"👤 Bot: @{esc(self.username)}",
            f"🔑 API iVAS: {'✅ terhubung' if err is None else '❌ bermasalah'}",
            f"📨 SMS hari ini: {total if total is not None else '-'}",
            f"⏱️ Rate limit: {self.api.rate_limit_remaining if self.api.rate_limit_remaining is not None else '?'}"
            f"/{self.api.rate_limit_limit if self.api.rate_limit_limit is not None else '?'} tersisa",
            f"🔔 Watcher: {'ON ✅' if self.store.watch_enabled else 'OFF'} · target chat {esc(self.store.watch_target_chat)}",
            f"🎯 Filter: {len(self.store.watch_keywords)} keyword, {len(self.store.watched_numbers)} nomor",
        ]
        if err is not None:
            lines.append(f"⚠️ {self.err_text(err)}")
        self.reply(update, "\n".join(lines))

    # ---- SMS / OTP ----
    def cmd_sms(self, update: Dict[str, Any], args: str = "") -> None:
        limit = 10
        if args.isdigit():
            limit = min(int(args), 30)
        body = self.api.messages(per_page=max(limit, 10))
        msgs = body.get("data", [])
        self.reply(update, fmt_sms_list(msgs, limit=limit, title="SMS masuk (hari ini, UTC)"))

    def cmd_smsd(self, update: Dict[str, Any], args: str = "") -> None:
        date = args.strip()
        if not DATE_RE.match(date):
            self.reply(update, "Format salah. Contoh: /smsd 2026-12-18")
            return
        body = self.api.messages(start_date=date, end_date=date, per_page=50)
        msgs = body.get("data", [])
        self.reply(update, fmt_sms_list(msgs, limit=15, title=f"SMS {date}"))

    def cmd_otp(self, update: Dict[str, Any], args: str = "") -> None:
        body = self.api.messages(per_page=200)
        msgs = [m for m in body.get("data", []) if looks_like_otp(str(m.get("message", "")))]
        if not msgs:
            self.reply(update, "📭 Belum ada OTP hari ini.")
            return
        lines = [f"🔐 <b>OTP hari ini</b> — {len(msgs)} pesan berkode"]
        for m in msgs[:10]:
            code = pick_code(str(m.get("message", "")))
            lines.append(
                f"• <code>{esc(m.get('number'))}</code> ({esc(m.get('source'))}) "
                f"→ <b>{esc(code)}</b>"
                f" · {esc(str(m.get('received_at', ''))[11:19])} UTC"
            )
        self.reply(update, "\n".join(lines))

    def cmd_num(self, update: Dict[str, Any], args: str = "") -> None:
        number = args.strip()
        if not number.isdigit():
            self.reply(update, "Contoh: /num 258840000001")
            return
        body = self.api.messages(number=number, per_page=50)
        msgs = body.get("data", [])
        self.reply(update, fmt_sms_list(msgs, limit=15, title=f"SMS nomor {number}"))

    # ---- Nomor & statistik ----
    def cmd_numbers(self, update: Dict[str, Any], args: str = "") -> None:
        parts = args.split()
        page = 1
        range_name = None
        if parts:
            if parts[0].isdigit():
                page = max(int(parts[0]), 1)
                if len(parts) > 1:
                    range_name = " ".join(parts[1:])
            else:
                range_name = " ".join(parts)
        body = self.api.numbers(range_name=range_name, page=page, per_page=10)
        pag = body.get("pagination", {})
        self.reply(
            update,
            fmt_numbers_page(body.get("data", []), page=pag.get("current_page", page),
                             last_page=pag.get("last_page", 1), total=pag.get("total", 0)),
        )

    def cmd_stats(self, update: Dict[str, Any], args: str = "") -> None:
        parts = args.lower().split()
        days = 30
        group_by = "day"
        for p in parts:
            if p in ("7d", "7"):
                days = 7
            elif p in ("30d", "30"):
                days = 30
            elif p in ("92d", "92"):
                days = 92
            elif p in ("day", "week", "month"):
                group_by = p
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=days - 1)
        body = self.api.statistics(start_date=start.isoformat(), end_date=end.isoformat(),
                                   group_by=group_by)
        text = fmt_statistics(body)
        text += fmt_breakdown(body.get("breakdown", []))
        self.reply(update, text)

    def cmd_top(self, update: Dict[str, Any], args: str = "") -> None:
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=29)
        body = self.api.statistics(start_date=start.isoformat(), end_date=end.isoformat())
        top = body.get("top_numbers", [])
        if not top:
            self.reply(update, "📭 Belum ada data top nomor (30 hari terakhir).")
            return
        lines = ["🏆 <b>Top nomor (30 hari)</b>"]
        for i, t in enumerate(top, 1):
            lines.append(
                f"{i}. <code>{esc(t.get('number'))}</code> · {esc(t.get('range_name'))} · "
                f"{t.get('messages', 0):,} pesan"
            )
        self.reply(update, "\n".join(lines))

    # ---- Watcher ----
    def cmd_watch(self, update: Dict[str, Any], args: str = "") -> None:
        parts = args.split()
        sub = parts[0].lower() if parts else ""
        rest = " ".join(parts[1:])

        if sub == "on":
            self.store.watch_enabled = True
            self.reply(update, "✅ Watcher ON — SMS baru akan diteruskan ke chat target.")
        elif sub == "off":
            self.store.watch_enabled = False
            self.reply(update, "⏸️ Watcher OFF.")
        elif sub == "target":
            self.store.watch_target_chat = self.chat_id(update)
            self.store.watch_enabled = True
            kind = "grup" if self.chat_id(update) < 0 else "chat"
            self.reply(
                update,
                f"🎯 Chat ini ({kind} {self.chat_id(update)}) jadi target notifikasi OTP. Watcher ON.",
            )
        elif sub == "filter":
            if not rest:
                self.reply(update, "Contoh: /watch filter google")
                return
            ok = self.store.add_keyword(rest)
            self.reply(update, f"✅ Filter '{esc(rest)}' {'ditambahkan' if ok else 'sudah ada'}.")
        elif sub == "filters":
            kws = self.store.watch_keywords
            if not kws:
                self.reply(update, "Filter kosong — semua SMS diteruskan.")
            else:
                self.reply(update, "🎯 Filter aktif:\n• " + "\n• ".join(esc(k) for k in kws))
        elif sub == "unfilter":
            ok = self.store.remove_keyword(rest)
            self.reply(update, f"{'✅' if ok else '❌'} Filter '{esc(rest)}' {'dihapus' if ok else 'tidak ada'}.")
        elif sub == "clearfilters":
            self.store.clear_keywords()
            self.reply(update, "🧹 Semua filter dihapus.")
        elif sub == "number":
            if not rest.isdigit():
                self.reply(update, "Contoh: /watch number 258840000001")
                return
            ok = self.store.add_watched_number(rest)
            self.reply(update, f"✅ Nomor {rest} {'dipantau' if ok else 'sudah ada di daftar'}.")
        elif sub == "numbers":
            nums = self.store.watched_numbers
            if not nums:
                self.reply(update, "Daftar nomor dipantau kosong — semua nomor dipantau.")
            else:
                self.reply(update, "👁️ Nomor dipantau:\n• " + "\n• ".join(esc(n) for n in nums))
        elif sub == "unnumber":
            ok = self.store.remove_watched_number(rest)
            self.reply(update, f"{'✅' if ok else '❌'} Nomor {esc(rest)} {'dihapus' if ok else 'tidak ada'}.")
        elif sub == "clearnumbers":
            self.store.clear_watched_numbers()
            self.reply(update, "🧹 Semua nomor dipantau dihapus.")
        else:
            self.reply(update, (
                "🔔 <b>Watcher</b>\n"
                "/watch on|off\n"
                "/watch target (lakukan di grup tujuan)\n"
                "/watch filter &lt;kata&gt; · /watch filters · /watch unfilter &lt;kata&gt; · /watch clearfilters\n"
                "/watch number &lt;nomor&gt; · /watch numbers · /watch unnumber &lt;nomor&gt; · /watch clearnumbers"
            ))

    # ---------------------------------------------------------------- watcher
    def matches_filters(self, m: Dict[str, Any]) -> bool:
        kws = self.store.watch_keywords
        if kws:
            blob = f"{m.get('source', '')} {m.get('message', '')}".lower()
            if not any(k in blob for k in kws):
                return False
        nums = self.store.watched_numbers
        if nums and m.get("number") not in nums:
            return False
        return True

    def watcher_loop(self) -> None:
        """Polling SMS baru tiap POLL_SECONDS (default 60, aman utk rate limit)."""
        log.info("Watcher mulai (interval %ss).", self.config.poll_seconds)
        while True:
            try:
                if self.store.watch_enabled:
                    msgs = self.api.recent_messages_for_watch()
                    for m in reversed(msgs):  # oldest first
                        fp = self.fingerprint(m)
                        if self.store.is_seen(fp):
                            continue
                        self.store.add_seen(fp, time.time())
                        if self.matches_filters(m):
                            target = self.store.watch_target_chat
                            if target is None:
                                target = next(iter(self.config.owner_ids), None)
                            if target:
                                text = "🚨 <b>SMS BARU</b>\n" + fmt_message_sms(m)
                                try:
                                    self.tg.send(target, text)
                                except Exception as exc:
                                    log.error("Gagal kirim notifikasi: %s", exc)
            except IvasApiError as exc:
                log.warning("Watcher API error: %s", exc)
            except Exception:
                log.error("Watcher loop error:\n%s", traceback.format_exc())
            time.sleep(self.config.poll_seconds)

    # ---------------------------------------------------------------- run
    def run(self) -> None:
        me = self.tg.call("getMe")
        self.username = me.get("username")
        log.info("Bot @%s aktif. Owner: %s", self.username, self.config.owner_ids)

        if self.config.watch_default:
            self.store.watch_enabled = True

        threading.Thread(target=self.watcher_loop, daemon=True).start()

        log.info("Long polling dimulai...")
        while True:
            try:
                for update in self.tg.get_updates():
                    self.tg.ack_update(update)
                    if "message" in update or "edited_message" in update:
                        threading.Thread(target=self.handle, args=(update,), daemon=True).start()
            except Exception as exc:
                log.error("Polling error: %s", exc)
                time.sleep(5)


def main() -> None:
    try:
        IvasBot().run()
    except ConfigError as exc:
        print(str(exc))
        raise SystemExit(1)
    except KeyboardInterrupt:
        print("Bot berhenti.")


if __name__ == "__main__":
    main()