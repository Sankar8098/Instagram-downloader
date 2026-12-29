import logging
import os
from pyrogram import Client, filters, StopPropagation
from pyrogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from pyrogram.errors import UserNotParticipant, ChatAdminRequired
from config import OWNER

# ───────────── Force Subscribe Settings ─────────────
# ek se zyada channel ho to space se alag karo
AUTH_CHANNELS = list(map(int, os.environ.get("AUTH_CHANNEL", "-1002553442366").split()))
FSUB_PIC = os.environ.get("FSUB_PIC", "https://i.ibb.co/hJzKT4fv/photo.jpg")
SUCCESS_PIC = os.environ.get("SUCCESS_PIC", "https://i.ibb.co/C3DWKpxV/photo.jpg")

FSUB_TEXT = """**👋 ʜᴇʏ {}, 🔐 sᴜʙsᴄʀɪᴘᴛɪᴏɴ ʀᴇǫᴜɪʀᴇᴅ

Tᴏ ᴄᴏɴᴛɪɴᴜᴇ ᴜsɪɴɢ ᴛʜɪs ʙᴏᴛ, ᴘʟᴇᴀsᴇ ᴊᴏɪɴ ᴏᴜʀ ᴜᴘᴅᴀᴛᴇs ᴄʜᴀɴɴᴇʟ 💬
Sᴇʀᴠᴇʀ ʟᴏᴀᴅ ɪs ʜɪɢʜ, sᴏ ᴀᴄᴄᴇss ɪs ʟɪᴍɪᴛᴇᴅ ᴛᴏ ᴏᴜʀ ᴄʜᴀɴɴᴇʟ ᴍᴇᴍʙᴇʀs ᴏɴʟʏ. 🚀**"""

FSUB_SUCCESS = """**🎉 ᴡᴇʟᴄᴏᴍᴇ ᴀʙᴏᴀʀᴅ, {}!

ᴛʜᴀɴᴋs ᴀ ʟᴏᴛ ғᴏʀ ᴊᴏɪɴɪɴɢ. ʏᴏᴜ'ʀᴇ ᴀʟʟ sᴇᴛ ᴀɴᴅ ᴄᴀɴ ɴᴏᴡ ᴜsᴇ ᴛʜᴇ sᴇʀᴠɪᴄᴇ ғʀᴇᴇʟʏ.
ᴡᴇ'ʀᴇ ʜᴀᴘᴘʏ ᴛᴏ ʜᴀᴠᴇ ʏᴏᴜ ᴡɪᴛʜ ᴜs ❤️.**"""

# channel_id -> (title, invite_link), taaki har message par naya link na bane
CHANNEL_LINKS = {}

async def has_joined(bot: Client, channel_id: int, user_id: int) -> bool:
    try:
        await bot.get_chat_member(channel_id, user_id)
        return True
    except UserNotParticipant:
        return False
    except Exception as e:
        logging.error(f"Error checking member status for channel {channel_id}: {e}")
        return True

async def check_all_channels_joined(bot: Client, user_id: int) -> bool:
    for channel_id in AUTH_CHANNELS:
        if not await has_joined(bot, channel_id, user_id):
            return False
    return True

async def get_channel_link(bot: Client, channel_id: int):
    if channel_id in CHANNEL_LINKS:
        return CHANNEL_LINKS[channel_id]
    chat = await bot.get_chat(channel_id)
    if chat.username:
        link = f"https://t.me/{chat.username}"
    else:
        link = chat.invite_link or await bot.export_chat_invite_link(channel_id)
    CHANNEL_LINKS[channel_id] = (chat.title, link)
    return CHANNEL_LINKS[channel_id]

async def is_subscribed(bot: Client, user_id: int):
    missing = []
    for channel_id in AUTH_CHANNELS:
        if await has_joined(bot, channel_id, user_id):
            continue
        try:
            missing.append(await get_channel_link(bot, channel_id))
        except ChatAdminRequired:
            logging.error(f"Bot not admin in auth channel {channel_id}")
        except Exception as e:
            logging.error(f"Failed to get invite link for {channel_id}: {e}")
    return missing

async def get_fsub(bot: Client, message: Message) -> bool:
    user_id = message.from_user.id
    if user_id == OWNER or not AUTH_CHANNELS:
        return True
    missing = await is_subscribed(bot, user_id)
    if not missing:
        return True
    buttons = []
    for i in range(0, len(missing), 2):
        row = []
        for j in range(2):
            if i + j < len(missing):
                title, link = missing[i + j]
                row.append(InlineKeyboardButton(f"{i + j + 1}. {title}", url=link))
        buttons.append(row)
    buttons.append([InlineKeyboardButton("🔄 𝖳𝗋𝗒 𝖠𝗀𝖺𝗂𝗇", callback_data="fsub_check")])
    await message.reply_photo(
        photo=FSUB_PIC,
        caption=FSUB_TEXT.format(message.from_user.mention),
        reply_markup=InlineKeyboardMarkup(buttons)
    )
    return False

@Client.on_message(filters.private & ~filters.user(OWNER) & ~filters.bot & ~filters.service & ~filters.me, group=-10)
async def global_fsub_checker(client: Client, message: Message):
    if not await get_fsub(client, message):
        raise StopPropagation

@Client.on_callback_query(filters.regex(r"^fsub_check$"))
async def fsub_try_again(client: Client, query: CallbackQuery):
    user = query.from_user
    if not await check_all_channels_joined(client, user.id):
        return await query.answer("❌ Join Fsub Channel First.", show_alert=True)
    await query.answer()
    try:
        await query.message.delete()
    except Exception as e:
        logging.error(f"Failed to delete fsub message for {user.id}: {e}")
    bot_user = await client.get_me()
    try:
        await client.send_photo(
            chat_id=user.id,
            photo=SUCCESS_PIC,
            caption=FSUB_SUCCESS.format(user.mention),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("▶️ 𝖲𝗍𝖺𝗋𝗍", url=f"https://telegram.me/{bot_user.username}?start=start")]])
        )
    except Exception as e:
        logging.error(f"Failed to send welcome message to {user.id}: {e}")
