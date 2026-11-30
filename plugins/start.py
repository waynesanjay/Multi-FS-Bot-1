# plugins/start.py
import asyncio
import time
import random
import string as ss_botz
from datetime import datetime, timedelta
from pyrogram import Client, filters
from pyrogram.enums import ParseMode, ChatAction
from pyrogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton,
)
from pyrogram.errors import FloodWait

from bot import Bot
from config import OWNER_ID, OWNER, BAN_SUPPORT, ADMIN_CHANNEL
from helper_func import (
    encode, decode, get_messages, is_subscribed, get_shortlink,
    get_exp_time, is_sub, admin,
    is_request_flood, log_request_attempt,
)


def _wait(e) -> int:
    return int(getattr(e, "value", None) or getattr(e, "x", None) or 1)


# ═══════════════════════════════════════════════════════════════════════
#  PHOTO HELPER — upload a local image once, then reuse its file_id
# ═══════════════════════════════════════════════════════════════════════
async def send_photo_cached(client: Bot, message: Message, photo: str, **kw):
    fid = client.photo_cache.get(photo, photo)
    try:
        sent = await message.reply_photo(photo=fid, **kw)
    except Exception:
        if fid != photo:                       # stale file_id → retry once
            client.photo_cache.pop(photo, None)
            sent = await message.reply_photo(photo=photo, **kw)
        else:
            raise
    if photo not in client.photo_cache and getattr(sent, "photo", None):
        client.photo_cache[photo] = sent.photo.file_id
    return sent


# ═══════════════════════════════════════════════════════════════════════
#  START COMMAND
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.command('start') & filters.private)
async def start_command(client: Bot, message: Message):
    user_id = message.from_user.id
    is_premium = await client.prem.is_premium_user(user_id)

    # banned?  (single lookup, not the whole ban list)
    if await client.db.ban_user_exist(user_id):
        return await message.reply_text(
            "<b>⛔️ You are Bᴀɴɴᴇᴅ from using this bot.</b>\n\n"
            "<i>Contact support if this is a mistake.</i>",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("Contact Support", url=BAN_SUPPORT)]]
            ),
        )

    # force-sub?
    if not await is_subscribed(client, user_id):
        return await not_joined(client, message)

    # verification?
    if await client.db.verification_status():
        cfg = await client.db.get_verification_cfg()
        vry_url = cfg["url"]
        vry_api = cfg["api"]
        vry_tut = cfg["tutorial"]
        vry_exp = await client.db.get_verify_expire()

        if user_id == OWNER_ID or await client.db.admin_exist(user_id):
            verify = {"is_verified": True, "verify_token": None,
                      "verified_time": time.time(), "link": ""}
        else:
            verify = await client.db.get_verify_status(user_id)

            if vry_url and vry_api:
                if verify["is_verified"] and vry_exp < (time.time() - verify["verified_time"]):
                    await client.db.update_verify_status(user_id, is_verified=False)

                if "verify_" in message.text:
                    _, token = message.text.split("_", 1)
                    if verify["verify_token"] != token:
                        return await message.reply(
                            "Your token is invalid or expired. Try again by clicking /start."
                        )
                    await client.db.update_verify_status(
                        user_id, is_verified=True, verified_time=time.time()
                    )
                    cur = await client.db.get_verify_count(user_id)
                    await client.db.set_verify_count(user_id, cur + 1)
                    return await message.reply(
                        f"✅ Verified! Valid for {get_exp_time(vry_exp)}.",
                        quote=True,
                    )

                if not verify["is_verified"] and not is_premium:
                    token = ''.join(random.choices(ss_botz.ascii_letters + ss_botz.digits, k=10))
                    await client.db.update_verify_status(user_id, verify_token=token, link="")
                    short = await get_shortlink(
                        vry_url, vry_api,
                        f"https://telegram.dog/{client.username}?start=verify_{token}",
                    )
                    prem_url = await client.db.get_premium_url()
                    return await send_photo_cached(
                        client, message, client.shortener_pic,
                        caption=(
                            f"<b>Your token has expired. Please refresh your token to continue.</b>\n\n"
                            f"<b>Token Timeout:</b> {get_exp_time(vry_exp)}\n\n"
                            f"<b>What is the token?</b>\n\n"
                            f"This is an ads token. Passing one ad allows you to use the bot "
                            f"for {get_exp_time(vry_exp)}."
                        ),
                        reply_markup=InlineKeyboardMarkup([
                            [InlineKeyboardButton("• ᴏᴘᴇɴ ʟɪɴᴋ •", url=short),
                             InlineKeyboardButton('• ᴛᴜᴛᴏʀɪᴀʟ •', url=vry_tut)],
                            [InlineKeyboardButton("• ʙᴜʏ ᴘʀᴇᴍɪᴜᴍ •", url=prem_url)],
                        ]),
                        quote=True,
                    )

    file_auto_del = await client.db.get_del_timer()

    if not await client.db.present_user(user_id):
        try:
            await client.db.add_user(user_id)
        except Exception:
            pass

    text = message.text

    if len(text) > 7:
        try:
            basic = text.split(" ", 1)[1]
            if basic.startswith("yu3elk"):
                base64_string = basic[6:-1]
            else:
                base64_string = basic

            if await client.db.get_shortner_status():
                if not is_premium and user_id != OWNER_ID and not basic.startswith("yu3elk"):
                    await short_url(client, message, base64_string)
                    return

        except Exception as e:
            print(f"Error processing start payload: {e}")
            return

        try:
            string = await decode(base64_string)
            args = string.split("-")
            if len(args) == 3:
                start = int(int(args[1]) / abs(client.db_channel.id))
                end = int(int(args[2]) / abs(client.db_channel.id))
                ids = range(start, end + 1) if start <= end else list(range(start, end - 1, -1))
            elif len(args) == 2:
                ids = [int(int(args[1]) / abs(client.db_channel.id))]
            else:
                return
        except Exception as e:
            print(f"decode error: {e}")
            return

        temp = await message.reply("<b>Please wait...</b>")
        try:
            messages = await get_messages(client, ids)
        except Exception as e:
            await message.reply_text("Something went wrong!")
            print(f"get_messages error: {e}")
            return
        finally:
            await temp.delete()

        sent_msgs = []
        custom = await client.db.get_custom_caption()
        hide = await client.db.get_hide_caption()
        btn_on = await client.db.get_button_status()
        btn = await client.db.get_button()
        protect = await client.db.get_protect_content()

        for msg in messages:
            orig = msg.caption.html if msg.caption else ""
            caption = f"{orig}\n\n{custom}" if (custom and not hide) else orig
            markup = InlineKeyboardMarkup([[InlineKeyboardButton(btn['text'], url=btn['url'])]]) if btn_on else None

            try:
                snt = await msg.copy(
                    chat_id=user_id, caption=caption,
                    parse_mode=ParseMode.HTML,
                    reply_markup=markup,
                    protect_content=protect,
                )
                await asyncio.sleep(0.5)
                sent_msgs.append(snt)
            except FloodWait as e:
                await asyncio.sleep(_wait(e))
                snt = await msg.copy(
                    chat_id=user_id, caption=caption,
                    parse_mode=ParseMode.HTML,
                    reply_markup=markup,
                    protect_content=protect,
                )
                sent_msgs.append(snt)
            except Exception:
                pass

        # Auto-delete is queued in Mongo and handled by the scheduler
        # (no sleeping inside the handler, survives restarts/sleep).
        if file_auto_del > 0 and sent_msgs:
            note = await message.reply(
                f"<b>Tʜɪs Fɪʟᴇ ᴡɪʟʟ ʙᴇ Dᴇʟᴇᴛᴇᴅ ɪɴ {get_exp_time(file_auto_del)}.</b>"
            )
            ids_to_delete = [m.id for m in sent_msgs] + [note.id]
            await client.db.add_autodel(user_id, ids_to_delete, file_auto_del)
    else:
        # welcome screen
        await send_photo_cached(
            client, message, client.start_pic,
            caption=client.start_msg.format(
                first=message.from_user.first_name,
                last=message.from_user.last_name,
                username=None if not message.from_user.username else '@' + message.from_user.username,
                mention=message.from_user.mention,
                id=message.from_user.id,
            ),
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("• ᴀʙᴏᴜᴛ", callback_data='about'),
                 InlineKeyboardButton("ʜᴇʟᴘ •", callback_data='help'),
                 InlineKeyboardButton("✖ ᴄʟᴏꜱᴇ", callback_data='close')],
            ]),
            message_effect_id=5104841245755180586,
        )


# ═══════════════════════════════════════════════════════════════════════
#  SHORTLINK WRAPPER
# ═══════════════════════════════════════════════════════════════════════
async def short_url(client: Bot, message: Message, base64_string: str):
    cfg = await client.db.get_shortener_cfg()
    if cfg["api"] == "Not Set" or cfg["url"] == "Not Set":
        return

    prem_link = f"https://t.me/{client.username}?start=yu3elk{base64_string}7"
    short_link = await get_shortlink(cfg["url"], cfg["api"], prem_link)
    tutorial = cfg["tutorial"]
    prem_url = await client.db.get_premium_url()

    await send_photo_cached(
        client, message, client.shortener_pic,
        caption=client.short_msg,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("• ᴏᴘᴇɴ ʟɪɴᴋ", url=short_link),
             InlineKeyboardButton("ᴛᴜᴛᴏʀɪᴀʟ •", url=tutorial)],
            [InlineKeyboardButton("• ʙᴜʏ ᴘʀᴇᴍɪᴜᴍ •", url=prem_url)],
        ]),
    )


# ═══════════════════════════════════════════════════════════════════════
#  NOT-JOINED (force-sub prompt)
# ═══════════════════════════════════════════════════════════════════════
async def not_joined(client: Bot, message: Message):
    temp = await message.reply("<b><i>Checking Subscription...</i></b>")
    user_id = message.from_user.id
    buttons = []
    count = 0

    try:
        all_channels = await client.db.show_channels()
        fs_exp = await client.db.get_fs_timer()
        for chat_id in all_channels:
            mode = await client.db.get_channel_mode(chat_id)
            await message.reply_chat_action(ChatAction.TYPING)

            if not await is_sub(client, user_id, chat_id):
                try:
                    if chat_id in client.chat_data_cache:
                        data = client.chat_data_cache[chat_id]
                    else:
                        data = await client.get_chat(chat_id)
                        client.chat_data_cache[chat_id] = data

                    name = data.title
                    if mode == "on" and not data.username:
                        invite = await client.create_chat_invite_link(
                            chat_id=chat_id, creates_join_request=True,
                            expire_date=datetime.utcnow() + timedelta(seconds=fs_exp) if fs_exp else None,
                        )
                        link = invite.invite_link
                    else:
                        if data.username:
                            link = f"https://t.me/{data.username}"
                        else:
                            invite = await client.create_chat_invite_link(
                                chat_id=chat_id,
                                expire_date=datetime.utcnow() + timedelta(seconds=fs_exp) if fs_exp else None,
                            )
                            link = invite.invite_link

                    buttons.append([InlineKeyboardButton(text=name, url=link)])
                    count += 1
                    await temp.edit(f"<b>{'! ' * count}</b>")

                except Exception as e:
                    print(f"Error with chat {chat_id}: {e}")
                    return await temp.edit(
                        f"<b>! Error, Contact developer: @{OWNER}</b>\n"
                        f"<blockquote>{e}</blockquote>"
                    )

        try:
            buttons.append([InlineKeyboardButton(
                text='♻️ Tʀʏ Aɢᴀɪɴ',
                url=f"https://t.me/{client.username}?start={message.command[1]}",
            )])
        except IndexError:
            pass

        await send_photo_cached(
            client, message, client.force_pic,
            caption=client.force_msg.format(
                first=message.from_user.first_name,
                last=message.from_user.last_name,
                username=None if not message.from_user.username else '@' + message.from_user.username,
                mention=message.from_user.mention,
                id=message.from_user.id,
            ),
            reply_markup=InlineKeyboardMarkup(buttons),
        )
    except Exception as e:
        print(f"Final Error: {e}")
        await temp.edit(
            f"<b>! Error, Contact developer: @{OWNER}</b>\n"
            f"<blockquote>{e}</blockquote>"
        )


# ═══════════════════════════════════════════════════════════════════════
#  /profile
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.command('profile') & filters.private)
async def profile_cmd(client: Bot, message: Message):
    user = message.from_user
    premium = await client.prem.is_premium_user(user.id)

    if premium:
        plan_line = "🔸 Plan: Premium"
        details = await client.prem.check_user_plan(user.id)
        details_line = f"🔸 Details: {details}"
        ads_line = "🔸 Ads: Disabled"
        req_line = "🔸 Requests: Enabled"
        footer = ""
    else:
        plan_line = "🔸 Plan: Free"
        details_line = ""
        ads_line = "🔸 Ads: Enabled"
        req_line = "🔸 Requests: Disabled"
        footer = f"\n\n🔓 Unlock Premium to get more benefits Contact: @{OWNER}"

    body = f"👤 Your Profile:\n\n{plan_line}\n"
    if details_line:
        body += f"{details_line}\n"
    body += f"{ads_line}\n{req_line}{footer}"

    await message.reply(f"<b>{body}</b>")


# ═══════════════════════════════════════════════════════════════════════
#  /help
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.command('help') & filters.private)
async def help_cmd(client: Bot, message: Message):
    await message.reply_text(
        text=client.help_txt,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton('• ʙᴀᴄᴋ', callback_data='start'),
             InlineKeyboardButton("ᴄʟᴏꜱᴇ •", callback_data="close")],
        ]),
        disable_web_page_preview=True,
    )


# ═══════════════════════════════════════════════════════════════════════
#  /cc  — full command list (owner + admins)
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.command('cc') & filters.private & admin)
async def cc_cmd(client: Bot, message: Message):
    text = (
        "<b>📋 Aʟʟ Cᴏᴍᴍᴀɴᴅs</b>\n\n"
        "<blockquote expandable><b>— Usᴇʀ —</b>\n"
        "/start — start the bot\n"
        "/profile — your premium status and plan\n"
        "/request &lt;name&gt; — request content (premium only)\n"
        "/help — help list\n\n"
        "<b>— Aᴅᴍɪɴ —</b>\n"
        "/settings — open settings panel\n"
        "/fsettings — global settings (owner only)\n"
        "/cc — this list\n"
        "/broadcast — normal broadcast\n"
        "/dbroadcast &lt;secs&gt; — broadcast with auto-delete\n"
        "/pbroadcast — broadcast and pin\n"
        "/batch — create batch link\n"
        "/genlink — create link for one post\n"
        "/custom_batch — custom batch\n"
        "/gl — auto-upload multiple files\n"
        "/gl1 — auto-upload one file\n"
        "/spoiler — reply to photo, resend as spoiler\n"
        "/hidespoiler — alias of /spoiler\n"
        "/fbroadcast — broadcast to all bots\n"
        "/fdbroadcast &lt;secs&gt; — broadcast all bots with auto-delete\n</blockquote>"
    )
    await message.reply(text)


# ═══════════════════════════════════════════════════════════════════════
#  /request  (premium only, max 3 per hour, per-bot)
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.command("request") & filters.private)
async def request_command(client: Bot, message: Message):
    user = message.from_user

    if not await client.prem.is_premium_user(user.id):
        prem_url = await client.db.get_premium_url()
        return await message.reply(
            "❌ Only premium users can make requests.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💎 Get Premium", url=prem_url)]
            ])
        )

    if await is_request_flood(client, user.id):
        return await message.reply(
            "⚠️ Too many requests! Please wait 1 hour.",
            quote=True
        )

    if len(message.text.split()) < 2:
        return await message.reply(
            "📝 Please include your request.\n"
            "Example: <code>/request The Batman 2022 4K</code>",
            quote=True
        )

    request_text = message.text.split(maxsplit=1)[1]

    try:
        await client.send_message(
            ADMIN_CHANNEL,
            f"🎯 <b>New Premium Request</b>\n\n"
            f"🤖 Bot: @{client.username}\n"
            f"👤 User: {user.mention}\n"
            f"🆔 ID: <code>{user.id}</code>\n"
            f"📝 Request: <code>{request_text}</code>\n\n"
            f"⏰ {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("👤 Profile", url=f"tg://user?id={user.id}")]
            ])
        )

        await log_request_attempt(client, user.id)

        await message.reply(
            "✅ Your request has been sent to our team!\n"
            "We'll notify you when it's available.",
            quote=True
        )

    except Exception as e:
        print(f"🚨 Request Error: {e}")
        await message.reply(
            "❌ Failed to send your request. Please try again later.",
            quote=True
        )


# ═══════════════════════════════════════════════════════════════════════
#  Fallback — unwanted messages (normal users only)
# ═══════════════════════════════════════════════════════════════════════
@Bot.on_message(filters.private & filters.text)
async def fallback_text_handler(client: Bot, message: Message):
    uid = message.from_user.id
    if uid == OWNER_ID or await client.db.admin_exist(uid):
        return
    if (message.chat.id, uid) in client.pending:
        return
    text = (message.text or "").strip()
    if text.startswith("/") and text[1:].split()[0].split("@")[0].lower() in {
        "start", "help", "request", "profile"
    }:
        return
    await message.reply(client.fallback_msg, quote=True)


@Bot.on_message(filters.private & ~filters.text & ~filters.service)
async def fallback_media_handler(client: Bot, message: Message):
    uid = message.from_user.id
    if uid == OWNER_ID or await client.db.admin_exist(uid):
        return
    if (message.chat.id, uid) in client.pending:
        return
    await message.reply(client.fallback_msg, quote=True)
