# plugins/broadcast.py
import asyncio
from pyrogram import Client, filters
from pyrogram.types import Message

from bot import Bot
from helper_func import admin
from broadcast_core import run_broadcast, spawn


REPLY_ERROR = "<code>Use this command as a reply to any telegram message without any spaces.</code>"


def _status(title, bot_id, s):
    return f"""<b><u>{title}</u></b> <code>({bot_id})</code>

Total Users: <code>{s['total']}</code>
Successful: <code>{s['successful']}</code>
Blocked Users: <code>{s['blocked']}</code>
Deleted Accounts: <code>{s['deleted']}</code>
Unsuccessful: <code>{s['failed']}</code>"""


# ═══════════════════════════════════════════════════════════════════════
#  /pbroadcast  —  broadcast + pin
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.private & filters.command('pbroadcast') & admin)
async def send_pin_text(client: Bot, message: Message):
    if not message.reply_to_message:
        msg = await message.reply("Reply to a message to broadcast and pin it.")
        await asyncio.sleep(8)
        return await msg.delete()

    broadcast_msg = message.reply_to_message
    users = await client.db.full_userbase()
    pls_wait = await message.reply("<i>ʙʀᴏᴀᴅᴄᴀꜱᴛ ᴘʀᴏᴄᴇꜱꜱɪɴɢ....</i>")

    async def send(chat_id):
        sent = await broadcast_msg.copy(chat_id)
        await client.pin_chat_message(chat_id=chat_id, message_id=sent.id, both_sides=True)
        return sent

    async def job():
        s = await run_broadcast(client, users, send)
        await pls_wait.edit(_status("ʙʀᴏᴀᴅᴄᴀꜱᴛ ᴄᴏᴍᴘʟᴇᴛᴇᴅ", client.bot_id, s))

    spawn(job())


# ═══════════════════════════════════════════════════════════════════════
#  /broadcast  —  normal broadcast
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.private & filters.command('broadcast') & admin)
async def send_text(client: Bot, message: Message):
    if not message.reply_to_message:
        msg = await message.reply(REPLY_ERROR)
        await asyncio.sleep(8)
        return await msg.delete()

    broadcast_msg = message.reply_to_message
    users = await client.db.full_userbase()
    pls_wait = await message.reply("<i>ʙʀᴏᴀᴅᴄᴀꜱᴛ ᴘʀᴏᴄᴇꜱꜱɪɴɢ....</i>")

    async def send(chat_id):
        return await broadcast_msg.copy(chat_id)

    async def job():
        s = await run_broadcast(client, users, send)
        await pls_wait.edit(_status("ʙʀᴏᴀᴅᴄᴀꜱᴛ...", client.bot_id, s))

    spawn(job())


# ═══════════════════════════════════════════════════════════════════════
#  /dbroadcast  —  broadcast with auto-delete
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.private & filters.command('dbroadcast') & admin)
async def delete_broadcast(client: Bot, message: Message):
    if not message.reply_to_message:
        msg = await message.reply(
            "Pʟᴇᴀsᴇ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴍᴇssᴀɢᴇ ᴛᴏ ʙʀᴏᴀᴅᴄᴀsᴛ ɪᴛ ᴡɪᴛʜ Aᴜᴛᴏ-Dᴇʟᴇᴛᴇ."
        )
        await asyncio.sleep(8)
        return await msg.delete()

    try:
        duration = int(message.command[1])
    except (IndexError, ValueError):
        return await message.reply(
            "<b>Pʟᴇᴀsᴇ ᴜsᴇ ᴀ ᴠᴀʟɪᴅ ᴅᴜʀᴀᴛɪᴏɴ ɪɴ sᴇᴄᴏɴᴅs.</b>\n"
            "Usᴀɢᴇ: <code>/dbroadcast 300</code> (reply to a message)"
        )

    broadcast_msg = message.reply_to_message
    users = await client.db.full_userbase()
    pls_wait = await message.reply("<i>Broadcast with auto-delete processing....</i>")

    async def send(chat_id):
        return await broadcast_msg.copy(chat_id)

    async def job():
        s = await run_broadcast(client, users, send, auto_delete=duration)
        await pls_wait.edit(_status("Bʀᴏᴀᴅᴄᴀsᴛɪɴɢ ᴡɪᴛʜ Aᴜᴛᴏ-Dᴇʟᴇᴛᴇ...", client.bot_id, s))

    spawn(job())
