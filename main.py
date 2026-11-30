# main.py
import asyncio
import os
import time
import pyrogram.utils
import aiohttp
from aiohttp import web
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import BOTS, PORT, LOGGER
from bot import Bot
from web import web_server


# ═══════════════════════════════════════════════════════════════════════
#  Compute MIN_CHANNEL_ID from the most-negative channel across all bots
# ═══════════════════════════════════════════════════════════════════════
_min_channel = min(
    (cfg["channel_id"] for cfg in BOTS if cfg.get("channel_id")),
    default=0,
)
if _min_channel < 0:
    pyrogram.utils.MIN_CHANNEL_ID = _min_channel - 1


# ═══════════════════════════════════════════════════════════════════════
#  Scheduler tasks
# ═══════════════════════════════════════════════════════════════════════
async def daily_reset_task(clients):
    for bot in clients:
        try:
            await bot.db.reset_all_verify_counts()
        except Exception as e:
            LOGGER(__name__).warning(f"[{bot.bot_id}] reset verify: {e}")


async def premium_cleanup_task(clients):
    for bot in clients:
        try:
            await bot.prem.remove_expired_users()
        except Exception as e:
            LOGGER(__name__).warning(f"[{bot.bot_id}] premium cleanup: {e}")


async def autodelete_task(clients):
    """Deletes delivered files whose timer is up (persisted in Mongo)."""
    for bot in clients:
        try:
            docs = await bot.db.pop_due_autodel(limit=100)
        except Exception as e:
            LOGGER(__name__).warning(f"[{bot.bot_id}] autodel fetch: {e}")
            continue
        for d in docs:
            ids = d.get("ids", [])
            for i in range(0, len(ids), 100):
                try:
                    await bot.delete_messages(d["chat_id"], ids[i:i + 100])
                except Exception:
                    pass
            try:
                await bot.send_message(
                    d["chat_id"],
                    "<b><i>Time is over Your files has been deleted. ✅</i></b>",
                )
            except Exception:
                pass
            await asyncio.sleep(0.05)


async def keepalive_ping():
    """Hit our own PUBLIC url so Koyeb doesn't scale the service to zero."""
    url = os.environ.get("PING_URL")
    if not url:
        return
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=15)) as r:
                await r.read()
    except Exception as e:
        LOGGER(__name__).warning(f"keepalive ping failed: {e}")


# ═══════════════════════════════════════════════════════════════════════
#  Main entry
# ═══════════════════════════════════════════════════════════════════════
async def main():
    clients = []
    for cfg in BOTS:
        if not cfg.get("token") or not cfg.get("channel_id"):
            LOGGER(__name__).warning(
                f"Skipping {cfg.get('bot_id')} — missing token or channel_id"
            )
            continue
        clients.append(Bot(
            token=cfg["token"],
            channel_id=cfg["channel_id"],
            bot_id=cfg["bot_id"],
        ))

    if not clients:
        LOGGER(__name__).error("No bot tokens configured. Exiting.")
        return

    for bot in clients:
        await bot.start()

    for bot in clients:
        bot._all_clients = clients

    scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")
    scheduler.add_job(
        premium_cleanup_task, "interval", seconds=300,
        args=[clients], misfire_grace_time=60, coalesce=True, max_instances=1,
    )
    scheduler.add_job(
        autodelete_task, "interval", seconds=20,
        args=[clients], misfire_grace_time=30, coalesce=True, max_instances=1,
    )
    scheduler.add_job(
        keepalive_ping, "interval", seconds=240,
        misfire_grace_time=60, coalesce=True, max_instances=1,
    )
    scheduler.add_job(
        daily_reset_task, "cron", hour=0, minute=0, args=[clients],
    )
    scheduler.start()

    app = web.AppRunner(await web_server())
    await app.setup()
    await web.TCPSite(app, "0.0.0.0", int(PORT)).start()

    LOGGER(__name__).info(
        f"✅ {len(clients)} bot(s) running: "
        f"{', '.join(b.bot_id for b in clients)}"
    )

    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        LOGGER(__name__).info("Shutting down...")
