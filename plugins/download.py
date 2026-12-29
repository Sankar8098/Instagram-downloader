import asyncio
import tempfile
import time
from pathlib import Path

from pyrogram import Client, enums, filters
from pyrogram.errors import FloodWait
from pyrogram.types import Message

import captions
import config
import instagram
import reel_engine
from database import db_manager

SEMAPHORE = asyncio.Semaphore(config.MAX_CONCURRENT)
BUSY: set[int] = set()


def size(n: float) -> str:
    return f"{n / 1048576:.1f} MB"


class Progress:
    """Status message me progress bar; FloodWait se bachne ke liye kuch seconds me ek edit."""

    def __init__(self, status: Message, interval: int):
        self.status = status
        self.interval = interval  # group me Telegram ki limit sakht hai
        self.title = ""
        self.last = 0.0
        self.start = time.time()

    async def update(self, title: str, done: float, total: float, speed: float = 0, eta: float = 0):
        now = time.time()
        if title != self.title:  # naya step, speed dobara se gino
            self.title, self.start = title, now
        if now - self.last < self.interval or not total:
            return
        self.last = now
        speed = speed or done / max(now - self.start, 1)
        eta = eta or max(total - done, 0) / max(speed, 1)
        ratio = min(done / total, 1)
        filled = int(ratio * 12)
        text = (
            f"**{title}**\n\n"
            f"`{'█' * filled}{'░' * (12 - filled)}` **{ratio:.0%}**\n\n"
            f"📦 {size(done)} / {size(total)}\n"
            f"⚡ {size(speed)}/s  •  ⏳ {int(eta)} வினாடிகள்"
        )
        try:
            await self.status.edit_text(text)
        except Exception:
            pass  # progress fail ho to download/upload na ruke


async def send_file(client: Client, message: Message, path: Path, meta: dict, index: int, total: int,
                    bar: Progress, title: str, is_reel: bool, summary: str):
    action = (
        enums.ChatAction.UPLOAD_VIDEO
        if path.suffix.lower() in instagram.VIDEO_EXT
        else enums.ChatAction.UPLOAD_PHOTO
    )
    last_action = 0.0

    async def show_action():
        nonlocal last_action
        if time.time() - last_action < 4:  # action ~5s me gayab ho jata hai
            return
        last_action = time.time()
        try:
            await client.send_chat_action(chat_id=message.chat.id, action=action)
        except Exception:
            pass

    async def on_upload(current: int, total: int):
        await show_action()
        await bar.update(title, current, total)

    for attempt in range(3):
        try:
            await show_action()
            if path.suffix.lower() in instagram.VIDEO_EXT:
                path = await instagram.ensure_audio(path)
                info = await instagram.video_info(path)
                res = f"{info['width']}x{info['height']}" if info.get("width") else ""
                await message.reply_video(
                    str(path), caption=captions.build(meta, index, total, True, path.stat().st_size, res,
                                           is_reel, summary),
                    parse_mode=enums.ParseMode.HTML, supports_streaming=True,
                    progress=on_upload, **info
                )
            else:
                # document = Telegram compress nahi karta, original quality milti hai
                await message.reply_document(
                    str(path), caption=captions.build(meta, index, total, False, path.stat().st_size,
                                           summary=summary),
                    parse_mode=enums.ParseMode.HTML, force_document=True, progress=on_upload
                )
            return
        except FloodWait as e:
            if attempt == 2:
                raise
            await asyncio.sleep(e.value + 1)


def album_batches(files):
    for start in range(0, len(files), 10):
        yield start, files[start:start + 10]


async def send_album(message, batch, start, total, meta, summary, status):
    from pyrogram.types import InputMediaPhoto, InputMediaVideo
    from pyrogram.errors import BadRequest
    group = []
    for index, path in enumerate(batch, start + 1):
        video = path.suffix.lower() in instagram.VIDEO_EXT
        if not video and (path.suffix.lower() not in (".jpg", ".jpeg", ".png") or path.stat().st_size > 10*1024**2):
            return False
        if video:
            path = await instagram.ensure_audio(path)
        info = await instagram.video_info(path) if video else {}
        res = f"{info['width']}x{info['height']}" if info.get("width") else ""
        caption = captions.build(meta, index, total, video, path.stat().st_size, res, False, summary) if index == start + 1 else ""
        cls = InputMediaVideo if video else InputMediaPhoto
        group.append(cls(str(path), caption=caption, parse_mode=enums.ParseMode.HTML, **info))
    await status.edit_text(f"📤 ஆல்பத்தை அனுப்புகிறேன் ({start+1}–{start+len(batch)}/{total})")
    for attempt in range(3):
        try:
            await message.reply_media_group(group)
            return True
        except BadRequest:
            return False
        except FloodWait as exc:
            if attempt == 2:
                raise
            await asyncio.sleep(exc.value + 1)


@Client.on_message(filters.private & filters.command(["fix", "merge"]))
async def local_video(client: Client, message: Message):
    # /fix is a reply to a video. /merge is an audio caption replying to a video.
    source = message.reply_to_message
    merge = message.command[0].lower() == "merge"
    original = (source.video or source.document or source.animation) if source else None
    track = (message.audio or message.voice or message.document) if merge else None
    if not original or (merge and not track):
        return await message.reply_text(
            "வீடியோவை அனுப்பி அதற்கு Reply செய்து /fix அனுப்புங்கள்.\n"
            "தனி ஆடியோ சேர்க்க, வீடியோவுக்கு Reply செய்து ஆடியோ கோப்பின் caption-ல் /merge கொடுங்கள்."
        )
    if any((part.file_size or 0) > config.MAX_FILE_SIZE for part in (original, track) if part):
        return await message.reply_text("கோப்பு 2 GB அளவைத் தாண்டுகிறது.")
    uid = message.from_user.id
    if uid in BUSY:
        return await message.reply_text("⏳ முந்தைய வேலை முடியும் வரை காத்திருங்கள்.")
    status = await message.reply_text("🎬 கோப்பைச் சரிபார்க்கிறேன்...")
    BUSY.add(uid)
    try:
        async with SEMAPHORE:
            with tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                video = await source.download(file_name=str(folder / "input.bin"))
                audio = await message.download(file_name=str(folder / "track.bin")) if merge else None
                if not video or (merge and not audio):
                    raise instagram.DownloadError("கோப்பைப் பதிவிறக்க முடியவில்லை.")
                result = folder / "InstaThozhan.mp4"
                await reel_engine.prepare_upload(Path(video), Path(audio) if audio else None, result)
                if result.stat().st_size > config.MAX_FILE_SIZE:
                    raise instagram.DownloadError("முடிவுக் கோப்பு 2 GB அளவைத் தாண்டுகிறது.")
                await message.reply_video(str(result), supports_streaming=True,
                                          **await instagram.video_info(result))
                await status.delete()
    except instagram.DownloadError as exc:
        await status.edit_text(f"❌ {exc}")
    except Exception as exc:
        print(f"Local video failed: {type(exc).__name__}")
        await status.edit_text("கோப்பை மாற்ற முடியவில்லை. வீடியோ மற்றும் ஆடியோ கோப்புகளைச் சரிபாருங்கள்.")
    finally:
        BUSY.discard(uid)


@Client.on_message((filters.private | filters.group) & filters.text & (~filters.regex(r"^/") | filters.command(["original", "silent"])))
async def handle_link(client: Client, message: Message):
    url = instagram.find_link(message.text)
    private = message.chat.type == enums.ChatType.PRIVATE
    if not url:
        if private:  # group me bina link wale message ignore
            await message.reply_text("❌ Instagram ரீல் அல்லது பதிவின் இணைப்பை அனுப்புங்கள்.")
        return

    # anonymous admin / channel ke naam se message me from_user nahi hota
    sender = message.from_user or message.sender_chat
    user_id = sender.id if sender else message.chat.id
    if user_id in BUSY:
        await message.reply_text("⏳ முந்தைய பதிவிறக்கம் முடியும் வரை காத்திருங்கள்.")
        return

    BUSY.add(user_id)
    status = None
    try:
        status = await message.reply_text("⏳ **உங்கள் கோரிக்கை வரிசையில் உள்ளது...**")
        async with SEMAPHORE:
            await status.edit_text("📥 **சிறந்த தரத்தில் பதிவிறக்குகிறேன்...**")
            with tempfile.TemporaryDirectory() as tmp:
                bar = Progress(status, 3 if private else 6)
                files = await reel_engine.download(url, Path(tmp), bar.update,
                                                 allow_silent=message.text.lower().startswith("/silent"))
                many = len(files) > 1
                count = f" ({len(files)} கோப்புகள்)" if many else ""
                await status.edit_text(f"📤 **பதிவேற்றுகிறேன்{count}...**")
                videos = sum(f.suffix.lower() in instagram.VIDEO_EXT for f in files)
                summary = captions.post_summary(videos, len(files) - videos)
                is_reel = "/reel" in url.lower()
                sent = 0
                meta = instagram.read_meta(Path(tmp) / "media")
                original = message.text.lower().startswith("/original")
                for start, batch in album_batches(files):
                    if (not original and len(batch) > 1
                            and all(p.stat().st_size <= config.MAX_FILE_SIZE for p in batch)
                            and await send_album(message, batch, start, len(files), meta, summary, status)):
                        sent += len(batch)
                        continue
                    for i, path in enumerate(batch, start + 1):
                        if path.stat().st_size > config.MAX_FILE_SIZE:
                            await message.reply_text(f"⚠️ கோப்பு எண் {i} 2 GB அளவைத் தாண்டுவதால் அதை அனுப்ப முடியவில்லை.")
                            continue
                        await send_file(client, message, path, meta, i, len(files),
                                        bar, f"📤 பதிவேற்றுகிறேன் {i}/{len(files)}" if many else "📤 பதிவேற்றுகிறேன்",
                                        is_reel, summary)
                        sent += 1
        await asyncio.to_thread(db_manager.add_download, user_id, sent)
        await status.delete()
    except instagram.DownloadError as e:
        await status.edit_text(f"❌ {e}")
    except Exception as e:
        print(f"❌ Error for {url}: {e!r}")
        if status:
            await status.edit_text("❌ பிழை ஏற்பட்டது. மீண்டும் முயற்சி செய்யுங்கள்.")
    finally:
        BUSY.discard(user_id)

