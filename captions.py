"""Upload hone wali file ke neeche ka stylish caption."""
from html import escape

import config

CAPTION_LIMIT = 700  # post caption ke liye; Telegram ki total limit 1024 hai


def _cut(text: str, limit: int) -> str:
    # Telegram emoji ko 2 characters ginta hai (UTF-16)
    raw = text.encode("utf-16-le")
    if len(raw) <= limit * 2:
        return text
    return raw[: limit * 2].decode("utf-16-le", errors="ignore").rstrip() + "…"


def _short(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def post_summary(videos: int, photos: int) -> str:
    """Post me total kitni files hain; ek file (reel) par kuch nahi."""
    if videos + photos < 2:
        return ""
    parts = []
    if photos:
        parts.append(f"🖼 {photos} {'படம்' if photos == 1 else 'படங்கள்'}")
    if videos:
        parts.append(f"🎬 {videos} {'வீடியோ' if videos == 1 else 'வீடியோக்கள்'}")
    return f"📥 <b>{videos + photos} கோப்புகள்</b> " + "  •  ".join(parts)


def build(meta: dict, index: int, total: int, is_video: bool, size: int, resolution: str = "",
          is_reel: bool = False, summary: str = "") -> str:
    title = "🎬 <b>Instagram வீடியோ</b>" if is_video else "🖼 <b>Instagram படம்</b>"
    if is_reel and total == 1:
        title = "🎬 <b>Instagram ரீல்</b>"
    if total > 1:
        title += f"  <b>{index}/{total}</b>"
    lines = [title, "━━━━━━━━━━━━━━"]
    if summary and index == 1:
        lines.append(summary)

    # carousel me creator aur post caption sirf pehli file par, baaki par repeat na ho
    first = index == 1
    user = meta.get("username")
    if first and user:
        lines.append(f'👤 <a href="https://www.instagram.com/{escape(user)}/">@{escape(user)}</a>')
    stats = []
    if first and meta.get("likes"):
        stats.append(f"❤️ {_short(meta['likes'])}")
    if first and meta.get("comments"):
        stats.append(f"💬 {_short(meta['comments'])}")
    if stats:
        lines.append("   ".join(stats))

    info = f"📦 {size / 1048576:.1f} MB"
    if resolution:
        info += f"  •  📐 {resolution}"
    lines.append(info)

    text = (meta.get("text") or "").strip()
    if first and text:
        lines.append(f"\n<blockquote expandable>{escape(_cut(text, CAPTION_LIMIT))}</blockquote>")

    lines.append(f"\n✨ <b>{escape(config.BOT_NAME)} மூலம் பதிவிறக்கப்பட்டது</b>")
    return "\n".join(lines)
