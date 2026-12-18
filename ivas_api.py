"""Client untuk iVAS Developer API v1 (https://www.ivasms.com/api/v1).

Menghormati rate limit resmi: 10 request/menit per akun (kami pakai 9 untuk aman),
termasuk Retry-After otomatis saat 429.
"""
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import requests

log = logging.getLogger("ivas.api")

BASE_URL = "https://www.ivasms.com/api/v1"


class IvasApiError(Exception):
    """Error terstruktur dari API iVAS."""

    def __init__(self, status: int, code: str, message: str, retry_after: Optional[int] = None):
        super().__init__(f"[{status}] {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


class IvasClient:
    """Client thread-safe dengan throttle internal."""

    def __init__(self, api_key: str, timeout: int = 20, base_url: str = BASE_URL):
        if not api_key:
            raise ValueError("API key iVAS kosong.")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
                "User-Agent": "ivas-telegram-bot/1.0",
            }
        )
        self._lock = threading.Lock()
        self._call_times: List[float] = []  # timestamp request 60 detik terakhir
        self._max_per_minute = 9  # limit resmi 10, sisakan buffer
        # Info rate limit terakhir (dari header X-RateLimit-*)
        self.rate_limit_remaining: Optional[int] = None
        self.rate_limit_limit: Optional[int] = None
        self.last_error: Optional[IvasApiError] = None

    # ---------------------------------------------------------------- internal
    def _throttle(self) -> None:
        """Tunggu jika sudah mendekati 9 request/menit."""
        while True:
            with self._lock:
                now = time.time()
                self._call_times = [t for t in self._call_times if now - t < 60]
                if len(self._call_times) < self._max_per_minute:
                    self._call_times.append(now)
                    return
                wait = 60 - (now - self._call_times[0]) + 1
            log.debug("Throttle API: menunggu %.1fs", wait)
            time.sleep(max(wait, 1))

    @staticmethod
    def _parse_error(resp: requests.Response) -> IvasApiError:
        retry_after = None
        code, message = "HTTP_ERROR", resp.text[:300]
        try:
            body = resp.json()
            err = body.get("error") or {}
            code = err.get("code", code)
            message = err.get("message", message)
            retry_after = err.get("retry_after") or resp.headers.get("Retry-After")
        except Exception:
            pass
        if retry_after is not None:
            try:
                retry_after = int(retry_after)
            except (TypeError, ValueError):
                retry_after = None
        return IvasApiError(resp.status_code, code, message, retry_after)

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None,
             _retried: bool = False) -> Dict[str, Any]:
        self._throttle()
        resp = None
        try:
            resp = self._session.get(f"{self.base_url}{path}", params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise IvasApiError(0, "NETWORK_ERROR", f"Gagal terhubung ke iVAS: {exc}") from exc

        # Catat info rate limit
        try:
            self.rate_limit_remaining = int(resp.headers.get("X-RateLimit-Remaining", ""))
        except (TypeError, ValueError):
            pass
        try:
            self.rate_limit_limit = int(resp.headers.get("X-RateLimit-Limit", ""))
        except (TypeError, ValueError):
            pass

        if resp.status_code == 429 and not _retried:
            err = self._parse_error(resp)
            wait = err.retry_after or 45
            log.warning("Rate limit iVAS (429). Tunggu %ss.", wait)
            time.sleep(wait)
            return self._get(path, params, _retried=True)

        if resp.status_code != 200:
            err = self._parse_error(resp)
            self.last_error = err
            raise err

        try:
            body = resp.json()
        except ValueError as exc:
            raise IvasApiError(resp.status_code, "BAD_JSON", "Respons bukan JSON valid.") from exc
        if not body.get("success", True):
            err_body = body.get("error") or {}
            err = IvasApiError(resp.status_code, err_body.get("code", "API_ERROR"),
                               err_body.get("message", "Unknown error"))
            self.last_error = err
            raise err
        return body

    # ---------------------------------------------------------------- endpoints
    def numbers(self, range_name: Optional[str] = None, page: int = 1,
                per_page: int = 20) -> Dict[str, Any]:
        params: Dict[str, Any] = {"page": page, "per_page": min(max(per_page, 1), 100)}
        if range_name:
            params["range_name"] = range_name
        return self._get("/numbers", params)

    def statistics(self, start_date: Optional[str] = None, end_date: Optional[str] = None,
                   group_by: str = "day") -> Dict[str, Any]:
        params: Dict[str, Any] = {"group_by": group_by}
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        return self._get("/statistics", params)

    def messages(self, number: Optional[str] = None, start_date: Optional[str] = None,
                 end_date: Optional[str] = None, per_page: int = 50,
                 page: int = 1) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "per_page": min(max(per_page, 1), 200),
            "page": page,
        }
        if number:
            params["number"] = number
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        return self._get("/messages", params)

    def recent_messages_for_watch(self) -> List[Dict[str, Any]]:
        """Pesan kemarin + hari ini (UTC) untuk polling — saran resmi iVAS,
        supaya tidak ada pesan hilang saat pergantian tengah malam UTC."""
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        body = self.messages(start_date=yesterday, per_page=200)
        return body.get("data", [])