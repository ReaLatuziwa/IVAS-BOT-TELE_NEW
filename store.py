"""State persisten bot (JSON ringan): seen messages, watch status, filter."""
import json
import threading
from pathlib import Path
from typing import Any, Dict, List


class Store:
    """JSON store kecil dengan thread-lock. File tunggal: data/state.json."""

    def __init__(self, data_dir: Path):
        self.path = data_dir / "state.json"
        self.lock = threading.RLock()
        data_dir.mkdir(parents=True, exist_ok=True)
        self._data: Dict[str, Any] = self._load()

    def _load(self) -> Dict[str, Any]:
        default: Dict[str, Any] = {
            "seen": {},            # fingerprint pesan -> timestamp
            "watch": {"enabled": False, "target_chat": None},
            "watch_keywords": [],  # filter opsional: source/pesan mengandung keyword
            "watched_numbers": [],  # filter opsional: hanya nomor ini
        }
        if self.path.exists():
            try:
                default.update(json.loads(self.path.read_text(encoding="utf-8")))
            except Exception:
                pass
        return default

    def save(self) -> None:
        with self.lock:
            self.path.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=1), encoding="utf-8"
            )

    # ---- seen messages (untuk polling, tidak spam ulang) ----
    def is_seen(self, fingerprint: str) -> bool:
        return fingerprint in self._data["seen"]

    def add_seen(self, fingerprint: str, ts: float) -> None:
        with self.lock:
            self._data["seen"][fingerprint] = ts
            cutoff = ts - 3 * 86400  # lupakan setelah 3 hari, saran resmi iVAS
            self._data["seen"] = {k: v for k, v in self._data["seen"].items() if v > cutoff}
            self.save()

    # ---- watcher OTP ----
    @property
    def watch_enabled(self) -> bool:
        return bool(self._data["watch"]["enabled"])

    @watch_enabled.setter
    def watch_enabled(self, value: bool) -> None:
        with self.lock:
            self._data["watch"]["enabled"] = bool(value)
            self.save()

    @property
    def watch_target_chat(self) -> Any:
        return self._data["watch"]["target_chat"]

    @watch_target_chat.setter
    def watch_target_chat(self, value: Any) -> None:
        with self.lock:
            self._data["watch"]["target_chat"] = value
            self.save()

    # ---- filter keyword (source/pesan) ----
    @property
    def watch_keywords(self) -> List[str]:
        return list(self._data.get("watch_keywords", []))

    def add_keyword(self, kw: str) -> bool:
        kw = kw.strip().lower()
        with self.lock:
            if kw and kw not in self._data["watch_keywords"]:
                self._data["watch_keywords"].append(kw)
                self.save()
                return True
            return False

    def remove_keyword(self, kw: str) -> bool:
        kw = kw.strip().lower()
        with self.lock:
            if kw in self._data["watch_keywords"]:
                self._data["watch_keywords"].remove(kw)
                self.save()
                return True
            return False

    def clear_keywords(self) -> None:
        with self.lock:
            self._data["watch_keywords"] = []
            self.save()

    # ---- filter nomor ----
    @property
    def watched_numbers(self) -> List[str]:
        return list(self._data.get("watched_numbers", []))

    def add_watched_number(self, number: str) -> bool:
        number = number.strip()
        with self.lock:
            if number and number not in self._data["watched_numbers"]:
                self._data["watched_numbers"].append(number)
                self.save()
                return True
            return False

    def remove_watched_number(self, number: str) -> bool:
        number = number.strip()
        with self.lock:
            if number in self._data["watched_numbers"]:
                self._data["watched_numbers"].remove(number)
                self.save()
                return True
            return False

    def clear_watched_numbers(self) -> None:
        with self.lock:
            self._data["watched_numbers"] = []
            self.save()