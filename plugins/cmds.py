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
            InlineKeyboardButton("📂 Source Code", url="https://github.com/Steve-Botz/Insta-Downloader-Bot")
        ]]),
    )
    user = message.from_user
    if user:
        name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "User"
        username = f"@{user.username}" if user.username else "None"

        if db_manager.add_user(user.id, name) and config.LOG_CHANNEL:
            log_text = (
                "#NewUserStartBot\n\n"
                "👤 User Info\n"
                f"🆔 ID: {user.id}\n"
                f"🗒️ Name: {name}\n"
                f"📜 Username: {username}"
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
        f"📊 **{config.BOT_NAME} Stats**\n\n"
        f"👥 Users: `{users}`\n"
        f"📥 Files Downloaded: `{downloads}`\n"
        f"⏱ Uptime: `{hours}h {rem // 60}m`\n"
        f"📊 Version: `V{config.BOT_VERSION}`"
    )


@Client.on_message(OWNER_ONLY & filters.command("restart"))
async def restart_bot(_, message: Message):
    steve = await message.reply_text("**🔄 Restarting bot...**")
    await asyncio.sleep(3)
    await steve.edit("**✅ Bot restarted successfully**")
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
        return await message.reply_text("**Jis message ko broadcast karna hai, uspe reply karke /broadcast bhejo.**")
    if BROADCAST_LOCK.locked():
        return await message.reply_text("**⏳ Ek broadcast pehle se chal raha hai.**")

    async with BROADCAST_LOCK:
        users = await asyncio.to_thread(db_manager.broadcast_users)
        status = await message.reply_text(f"**📢 Broadcast started: {len(users)} users**")
        count = {"success": 0, "blocked": 0, "failed": 0}

        def report(title: str, done: int) -> str:
            return (
                f"**{title}**\n\n"
                f"👥 Total: `{len(users)}`\n"
                f"📤 Done: `{done}`\n"
                f"✅ Success: `{count['success']}`\n"
                f"🗑 Blocked (DB se delete): `{count['blocked']}`\n"
                f"❌ Failed: `{count['failed']}`"
            )

        for done, user_id in enumerate(users, 1):
            count[await copy_to_user(source, user_id)] += 1
            if done % 25 == 0:
                try:
                    await status.edit_text(report("📢 Broadcasting...", done))
                except Exception:
                    pass
            await asyncio.sleep(0.05)

        await message.reply_text(report("✅ Broadcast completed", len(users)))
