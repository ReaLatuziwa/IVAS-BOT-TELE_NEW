"""Helper format pesan Telegram (HTML parse mode, escape konten)."""
import html
from typing import Any, Dict, List


def esc(text: Any) -> str:
    return html.escape(str(text if text is not None else ""))


def fmt_money(amount: float, currency: str = "USD") -> str:
    return f"{amount:.3f} {currency}"


def _money_str(earnings: Any) -> str:
    if not isinstance(earnings, dict) or not earnings:
        return "0 USD"
    return " · ".join(f"{fmt_money(v, k)}" for k, v in earnings.items())


def fmt_message_sms(m: Dict[str, Any], with_code: bool = True) -> str:
    """Satu SMS menjadi blok pendek."""
    from otp_parser import pick_code

    parts = [f"📱 <code>{esc(m.get('number'))}</code>"]
    parts.append(f"— {esc(m.get('source', 'Unknown'))}")
    received = str(m.get("received_at", ""))
    if "T" in received:
        parts.append(f"({esc(received.split('T')[1][:8])} UTC)")
    text = " ".join(parts)
    if with_code:
        code = pick_code(str(m.get("message", "")))
        if code:
            text += f"\n🔐 Kode: <code>{esc(code)}</code>"
    text += f"\n💬 {esc(m.get('message', ''))}"
    return text


def fmt_sms_list(messages: List[Dict[str, Any]], limit: int = 10, title: str = "Pesan") -> str:
    if not messages:
        return f"📭 {title}: tidak ada pesan."
    shown = min(limit, len(messages))
    lines = [f"📬 <b>{title}</b> — {len(messages)} pesan (tampilkan {shown})"]
    for m in messages[:limit]:
        lines.append("")
        lines.append(fmt_message_sms(m))
    return "\n".join(lines)


def fmt_number(n: Dict[str, Any]) -> str:
    rate = n.get("a2p_rate")
    rate_txt = f"{rate:.4f}" if isinstance(rate, (int, float)) else "-"
    return (
        f"📱 <code>{esc(n.get('number'))}</code> · {esc(n.get('range_name'))}\n"
        f"   💰 rate <b>{rate_txt}</b> {esc(n.get('currency', 'USD'))} · sejak {esc(str(n.get('assigned_at', ''))[:10])}"
    )


def fmt_numbers_page(items: List[Dict[str, Any]], page: int, last_page: int, total: int) -> str:
    if not items:
        return "📭 Kamu belum punya nomor di akun iVAS."
    lines = [f"📱 <b>Nomor kamu</b> — halaman {page}/{max(last_page, 1)} · total {total}"]
    for n in items:
        lines.append("")
        lines.append(fmt_number(n))
    return "\n".join(lines)


def fmt_statistics(body: Dict[str, Any]) -> str:
    summary = body.get("summary", {})
    period = body.get("period", {})
    lines = [
        "📊 <b>Statistik iVAS</b>",
        f"🗓️ Periode: {esc(period.get('start_date'))} → {esc(period.get('end_date'))} (per {esc(period.get('group_by'))})",
        f"📨 Total pesan: <b>{summary.get('total_messages', 0):,}</b> (A2P {summary.get('a2p_messages', 0):,} / P2P {summary.get('p2p_messages', 0):,})",
        f"💰 Earnings: <b>{_money_str(summary.get('earnings'))}</b>",
    ]
    top = body.get("top_numbers", [])
    if top:
        lines.append("")
        lines.append("🏆 <b>Top nomor</b>")
        for i, t in enumerate(top[:10], 1):
            lines.append(
                f"{i}. <code>{esc(t.get('number'))}</code> · {t.get('messages', 0):,} pesan · {_money_str(t.get('earnings'))}"
            )
    return "\n".join(lines)


def fmt_breakdown(breakdown: List[Dict[str, Any]], limit: int = 7) -> str:
    if not breakdown:
        return ""
    lines = ["", f"📈 <b>Breakdown</b> ({len(breakdown)} periode, terbaru di atas)"]
    for row in reversed(breakdown[-limit:]):
        lines.append(
            f"  • {esc(row.get('period'))}: {row.get('messages', 0):,} pesan · {_money_str(row.get('earnings'))}"
        )
    return "\n".join(lines)