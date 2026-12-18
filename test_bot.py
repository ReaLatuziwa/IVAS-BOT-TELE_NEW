"""Unit test cepat: parser OTP, config, store, formatter. Jalankan: python test_bot.py"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from otp_parser import extract_codes, looks_like_otp, pick_code  # noqa: E402
from store import Store  # noqa: E402
from formatters import fmt_message_sms  # noqa: E402


class TestOtpParser(unittest.TestCase):
    def test_google_style(self):
        msg = "G-482913 is your Google verification code."
        self.assertEqual(pick_code(msg), "G-482913")
        self.assertTrue(looks_like_otp(msg))

    def test_plain_digits(self):
        msg = "Kode verifikasi kamu: 483920. Berlaku 5 menit."
        self.assertEqual(pick_code(msg), "483920")
        self.assertTrue(looks_like_otp(msg))

    def test_phone_number_not_otp(self):
        msg = "Hubungi kami di +258840000001"
        # "258840000001" adalah digit-run panjang; harus TIDAK dianggap OTP
        self.assertNotIn("258840000001", extract_codes(msg))
        self.assertFalse(looks_like_otp(msg))

    def test_short_numbers_ignored(self):
        # "2026" dan "1500" (4 digit) memang tertangkap extract_codes,
        # tapi pesan TIDAK dianggap OTP karena tak ada kata kunci/kode berawalan.
        msg = "Paket aktif s.d 2026. Info 1500."
        self.assertFalse(looks_like_otp(msg))

    def test_prefixed_only(self):
        # "555-123": digit <4 jadi tidak ditangkap, tapi ada kata kunci "code" -> OTP.
        msg = "WhatsApp code: 555-123"
        self.assertEqual(extract_codes(msg), [])
        self.assertTrue(looks_like_otp(msg))

    def test_empty(self):
        self.assertEqual(extract_codes(""), [])
        self.assertFalse(looks_like_otp(""))


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(Path(self.tmp))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_seen_cycle(self):
        self.assertFalse(self.store.is_seen("fp1"))
        self.store.add_seen("fp1", 1000.0)
        self.assertTrue(self.store.is_seen("fp1"))

    def test_watch_toggle(self):
        self.assertFalse(self.store.watch_enabled)
        self.store.watch_enabled = True
        self.assertTrue(self.store.watch_enabled)
        self.store.watch_target_chat = -100123
        self.assertEqual(self.store.watch_target_chat, -100123)

    def test_keywords(self):
        self.assertTrue(self.store.add_keyword("Google"))
        self.assertFalse(self.store.add_keyword("google"))  # duplikat case-insensitive
        self.assertIn("google", self.store.watch_keywords)
        self.assertTrue(self.store.remove_keyword("google"))
        self.assertEqual(self.store.watch_keywords, [])

    def test_watched_numbers(self):
        self.assertTrue(self.store.add_watched_number("258840000001"))
        self.assertFalse(self.store.add_watched_number("258840000001"))
        self.assertEqual(self.store.watched_numbers, ["258840000001"])
        self.assertTrue(self.store.remove_watched_number("258840000001"))
        self.assertEqual(self.store.watched_numbers, [])

    def test_persist(self):
        self.store.add_keyword("google")
        store2 = Store(Path(self.tmp))
        self.assertEqual(store2.watch_keywords, ["google"])


class TestFormatter(unittest.TestCase):
    def test_fmt_message_escapes_html(self):
        m = {"number": "258", "source": "Google", "message": "<script>482913</script>"}
        out = fmt_message_sms(m)
        self.assertIn("&lt;script&gt;", out)
        self.assertNotIn("<script>", out)
        self.assertIn("482913", out)


class TestConfig(unittest.TestCase):
    def test_missing_env(self):
        from config import Config, ConfigError
        old = {k: os.environ.get(k) for k in ("IVAS_API_KEY", "TELEGRAM_BOT_TOKEN", "OWNER_IDS")}
        try:
            os.environ.pop("IVAS_API_KEY", None)
            os.environ.pop("TELEGRAM_BOT_TOKEN", None)
            os.environ.pop("OWNER_IDS", None)
            with self.assertRaises(ConfigError):
                Config().validate()
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main(verbosity=2)