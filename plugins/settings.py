import os
import sys
import asyncio
import config
from pyrogram import Client, filters
from pyrogram.types import Message, LinkPreviewOptions
from database import db_manager
from utils import WELCOME_TEXT, START_IMAGE


@Client.on_message(filters.private & filters.command("start"))
async def start_command(client: Client, message: Message):
    await client.send_message(
        message.chat.id,
        WELCOME_TEXT,
        # image text ke upar, screenshot jaisa
        link_preview_options=LinkPreviewOptions(
            url=START_IMAGE, prefer_large_media=True, show_above_text=True
        ),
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

@Client.on_message(filters.private & filters.user(config.OWNER) & filters.command("restart"))
async def restart_bot(_, message: Message):
    steve = await message.reply_text("**🔄 Restarting bot...**")
    await asyncio.sleep(3)
    await steve.edit("**✅ Bot restarted successfully**")
    os.execl(sys.executable, sys.executable, *sys.argv)
