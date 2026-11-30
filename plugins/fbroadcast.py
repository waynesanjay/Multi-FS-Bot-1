# plugins/fbroadcast.py
import asyncio
from pyrogram import filters
from pyrogram.types import Message

from bot import Bot
from config import OWNER_ID, ADMIN_CHANNEL, LOGGER
from helper_func import admin
from broadcast_core import run_broadcast, spawn


REPLY_ERROR = "<code>Reply to a message to broadcast it to all bots.</code>"


def _format_summary(results, auto_delete=None):
    header = (
        "<b>🌐 Fʙʀᴏᴀᴅᴄᴀsᴛ Cᴏᴍᴘʟᴇᴛᴇᴅ</b>"
        if not auto_delete else
        f"<b>🌐 Fʙʀᴏᴀᴅᴄᴀsᴛ (Aᴜᴛᴏ-Dᴇʟ {auto_delete}s) Cᴏᴍᴘʟᴇᴛᴇᴅ</b>"
    )

    grand_total = sum(r["total"] for r in results)
    grand_ok    = sum(r["successful"] for r in results)
    grand_blk   = sum(r["blocked"] for r in results)
    grand_del   = sum(r["deleted"] for r in results)
    grand_fail  = sum(r["failed"] for r in results)

    body = f"\n\n<b>Oᴠᴇʀᴀʟʟ</b>\n"
    body += f"• Total: <code>{grand_total}</code>\n"
    body += f"• ✅ Sent: <code>{grand_ok}</code>\n"
    body += f"• 🚫 Blocked: <code>{grand_blk}</code>\n"
    body += f"• 🗑 Deleted: <code>{grand_del}</code>\n"
    body += f"• ❌ Failed: <code>{grand_fail}</code>"

    per_bot = "\n\n<b>Pᴇʀ-Bᴏᴛ</b>\n"
    for r in results:
        per_bot += (
            f"• <b>{r['bot_id']}</b>: "
            f"<code>{r['successful']}</code> ✅ / "
            f"<code>{r['blocked']}</code> 🚫 / "
            f"<code>{r['deleted']}</code> 🗑 / "
            f"<code>{r['failed']}</code> ❌\n"
        )

    return header + body + per_bot


async def _run_fbroadcast(client, message, broadcast_msg, auto_delete=None):
    """
    A Message object is bound to the bot that received it, so it can only
    reach users of THAT bot. To reach every bot's users, the message is
    staged once in ADMIN_CHANNEL and each bot copies it from there.
    (All bots must be members/admins of ADMIN_CHANNEL.)
    """
    all_clients = client._all_clients

    try:
        staged = await broadcast_msg.copy(ADMIN_CHANNEL, disable_notification=True)
    except Exception as e:
        return await message.reply(
            "❌ Could not stage the message in ADMIN_CHANNEL.\n"
            "Make sure every bot is admin there.\n"
            f"<code>{e}</code>"
        )

    pls_wait = await message.reply(
        f"<i>🌐 Fʙʀᴏᴀᴅᴄᴀsᴛ ᴘʀᴏᴄᴇꜱꜱɪɴɢ "
        f"({len(all_clients)} bot(s))...</i>"
    )

    async def one_bot(b):
        empty = {"bot_id": b.bot_id, "total": 0, "successful": 0,
                 "blocked": 0, "deleted": 0, "failed": 0}
        try:
            users = await b.db.full_userbase()
        except Exception as e:
            LOGGER(__name__).warning(f"[fbroadcast] {b.bot_id} userbase: {e}")
            return empty

        async def send(chat_id):
            return await b.copy_message(
                chat_id=chat_id,
                from_chat_id=ADMIN_CHANNEL,
                message_id=staged.id,
            )

        res = await run_broadcast(b, users, send, auto_delete)
        res["bot_id"] = b.bot_id
        return res

    async def job():
        results = await asyncio.gather(*[one_bot(b) for b in all_clients])
        for r in results:
            LOGGER(__name__).info(
                f"[fbroadcast] {r['bot_id']}: "
                f"{r['successful']} ok, {r['blocked']} blocked, "
                f"{r['deleted']} deleted, {r['failed']} failed"
            )
        await pls_wait.edit(_format_summary(results, auto_delete))
        # keep the staged copy until auto-delete is over, then remove it
        if auto_delete:
            await asyncio.sleep(auto_delete + 30)
        try:
            await staged.delete()
        except Exception:
            pass

    spawn(job())


@Bot.on_message(filters.private & filters.command('fbroadcast') & admin)
async def fbroadcast(client: Bot, message: Message):
    if message.from_user.id != OWNER_ID:
        return await message.reply("⛔ Owner only.")
    if not message.reply_to_message:
        return await message.reply(REPLY_ERROR)
    await _run_fbroadcast(client, message, message.reply_to_message)


@Bot.on_message(filters.private & filters.command('fdbroadcast') & admin)
async def fdbroadcast(client: Bot, message: Message):
    if message.from_user.id != OWNER_ID:
        return await message.reply("⛔ Owner only.")
    if not message.reply_to_message:
        return await message.reply(REPLY_ERROR)

    try:
        duration = int(message.command[1])
        if duration < 5:
            return await message.reply("❌ Minimum auto-delete is <b>5s</b>.")
    except (IndexError, ValueError):
        return await message.reply(
            "Usᴀɢᴇ: <code>/fdbroadcast 300</code> "
            "(reply to a message — 300 = seconds until auto-delete)"
        )

    await _run_fbroadcast(client, message, message.reply_to_message, auto_delete=duration)
