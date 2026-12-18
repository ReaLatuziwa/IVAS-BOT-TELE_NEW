"""Ekstraksi kode OTP dari isi pesan SMS."""
import re
from typing import List

# Pola kode klasik ala "G-482913" (Google, dll.)
_PREFIXED = re.compile(r"\b([A-Z]-\d{3,8})\b")
# Grup digit 4-8 angka, tidak menempel digit lain (agar nomor telepon/ID panjang tidak salah dianggap OTP)
_DIGITS = re.compile(r"\d{4,8}")
# Kata kunci yang menandai pesan OTP (untuk skor kepercayaan)
_HINTS = re.compile(
    r"(otp|one[- ]?time|verification|verifikasi|verify|kode|code|confirm|pin|"
    r"security|login|token|authentication)",
    re.IGNORECASE,
)


def extract_codes(message: str) -> List[str]:
    """Kembalikan daftar kode kandidat (unik, urut sesuai kemunculan)."""
    if not message:
        return []
    found: List[str] = []
    for m in _PREFIXED.finditer(message):
        code = m.group(1)
        if code not in found:
            found.append(code)
    for m in _DIGITS.finditer(message):
        s, e = m.start(), m.end()
        # bukan bagian dari digit run yang lebih panjang (nomor telepon, dll.)
        if s > 0 and message[s - 1].isdigit():
            continue
        if e < len(message) and message[e].isdigit():
            continue
        code = m.group()
        if code not in found:
            found.append(code)
    return found


def looks_like_otp(message: str) -> bool:
    """Heuristik: ada kata kunci OTP ATAU kode berawalan (G-482913).
    Digit polos tanpa konteks (mis. tahun '2026') TIDAK dianggap OTP."""
    if not message:
        return False
    return bool(_HINTS.search(message) or _PREFIXED.search(message))


def pick_code(message: str) -> str:
    """Pilih kode paling mungkin: yang paling panjang dari kandidat."""
    codes = extract_codes(message)
    if not codes:
        return ""
    return max(codes, key=len)