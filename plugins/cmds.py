import asyncio
import time

from pyrogram import Client, filters
from pyrogram.types import Message

import config
from database import db_manager

START_TIME = time.time()
OWNER_ONLY = filters.private & filters.user(config.OWNER)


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
