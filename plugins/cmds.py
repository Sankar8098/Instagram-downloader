import asyncio
import os
import sys
import time
from pyrogram import Client, filters
from pyrogram.errors import FloodWait, InputUserDeactivated, UserIsBlocked
from pyrogram.types import Message, LinkPreviewOptions, InlineKeyboardButton, InlineKeyboardMarkup
import config
from database import db_manager
from utils import WELCOME_TEXT, START_IMAGE

START_TIME = time.time()
OWNER_ONLY = filters.private & filters.user(config.OWNER)
BROADCAST_LOCK = asyncio.Lock()


@Client.on_message(filters.private & filters.command("start"))
async def start_command(client: Client, message: Message):
    await client.send_message(
        message.chat.id,
        WELCOME_TEXT,
        link_preview_options=LinkPreviewOptions(
            url=START_IMAGE, prefer_large_media=True, show_above_text=True
        ),
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("📂 மூலக் குறியீடு", url="https://github.com/Steve-Botz/Insta-Downloader-Bot")
        ]]),
    )
    user = message.from_user
    if user:
        name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "பயனர்"
        username = f"@{user.username}" if user.username else "இல்லை"

        if db_manager.add_user(user.id, name) and config.LOG_CHANNEL:
            log_text = (
                "#NewUserStartBot\n\n"
                "👤 பயனர் விவரம்\n"
                f"🆔 ID: {user.id}\n"
                f"🗒️ பெயர்: {name}\n"
                f"📜 பயனர் பெயர்: {username}"
            )
            try:
                await client.send_message(config.LOG_CHANNEL, log_text)
            except Exception as e:
                print(f"⚠️ Could not send new user log: {e}")


@Client.on_message(OWNER_ONLY & filters.command("stats"))
async def stats_command(client: Client, message: Message):
    users, downloads = await asyncio.to_thread(db_manager.stats)
    hours, rem = divmod(int(time.time() - START_TIME), 3600)
    await message.reply_text(
        f"📊 **{config.BOT_NAME} புள்ளிவிவரங்கள்**\n\n"
        f"👥 பயனர்கள்: `{users}`\n"
        f"📥 பதிவிறக்கிய கோப்புகள்: `{downloads}`\n"
        f"⏱ இயங்கிய நேரம்: `{hours} மணி {rem // 60} நிமிடம்`\n"
        f"📊 பதிப்பு: `V{config.BOT_VERSION}`"
    )


@Client.on_message(OWNER_ONLY & filters.command("restart"))
async def restart_bot(_, message: Message):
    steve = await message.reply_text("**🔄 பாட்டை மீண்டும் தொடங்குகிறேன்...**")
    await asyncio.sleep(3)
    await steve.edit("**✅ மறுதொடக்கத்துக்குத் தயார்**")
    os.execl(sys.executable, sys.executable, *sys.argv)


async def copy_to_user(source: Message, user_id: int) -> str:
    for _ in range(3):
        try:
            await source.copy(user_id, reply_markup=source.reply_markup)
            return "success"
        except FloodWait as e:
            await asyncio.sleep(e.value + 1)
        except (UserIsBlocked, InputUserDeactivated):
            await asyncio.to_thread(db_manager.delete_user, user_id)
            return "blocked"
        except Exception as e:
            print(f"⚠️ Broadcast failed for {user_id}: {e}")
            return "failed"
    return "failed"


@Client.on_message(OWNER_ONLY & filters.command("broadcast"))
async def broadcast_command(_, message: Message):
    source = message.reply_to_message
    if not source:
        return await message.reply_text("**அனைவருக்கும் அனுப்ப வேண்டிய செய்திக்குப் பதிலாக /broadcast அனுப்புங்கள்.**")
    if BROADCAST_LOCK.locked():
        return await message.reply_text("**⏳ ஏற்கெனவே ஒரு செய்தி அனைவருக்கும் அனுப்பப்பட்டு வருகிறது.**")

    async with BROADCAST_LOCK:
        users = await asyncio.to_thread(db_manager.broadcast_users)
        status = await message.reply_text(f"**📢 {len(users)} பயனர்களுக்குச் செய்தி அனுப்பத் தொடங்கிவிட்டேன்**")
        count = {"success": 0, "blocked": 0, "failed": 0}

        def report(title: str, done: int) -> str:
            return (
                f"**{title}**\n\n"
                f"👥 மொத்தம்: `{len(users)}`\n"
                f"📤 முடிந்தவை: `{done}`\n"
                f"✅ அனுப்பியவை: `{count['success']}`\n"
                f"🗑 பட்டியலிலிருந்து நீக்கப்பட்டவர்கள்: `{count['blocked']}`\n"
                f"❌ தோல்வி: `{count['failed']}`"
            )

        for done, user_id in enumerate(users, 1):
            count[await copy_to_user(source, user_id)] += 1
            if done % 25 == 0:
                try:
                    await status.edit_text(report("📢 செய்தி அனுப்புகிறேன்...", done))
                except Exception:
                    pass
            await asyncio.sleep(0.05)

        await message.reply_text(report("✅ செய்தி அனுப்பும் பணி முடிந்தது", len(users)))
